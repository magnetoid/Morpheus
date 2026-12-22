"""One rule narrows a product list, for the shop's page and GraphQL alike (R11, v0.233.0).

The shop's product list kept its filters inline, so GraphQL could offer none of them without
a second copy. `catalog.listing.narrow` holds them now.
"""

from __future__ import annotations

from decimal import Decimal

from django.http import QueryDict
from django.test import TestCase
from djmoney.money import Money

from core.hooks import MorpheusEvents, hook_registry
from plugins.installed.catalog import listing
from plugins.installed.catalog.models import (
    Attribute,
    AttributeValue,
    Category,
    Collection,
    Product,
    ProductAttribute,
)


def _product(slug, price, **kw):
    return Product.objects.create(
        name=slug.title(), slug=slug, sku=slug.upper(), status='active',
        price=Money(Decimal(price), 'USD'), **kw,
    )  # fmt: skip


def _narrow(query=''):
    return listing.narrow(Product.objects.shoppable(), QueryDict(query))


def _slugs(result):
    return [p.slug for p in result.queryset]


class NarrowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.outdoor = Category.objects.create(name='Outdoor', slug='outdoor')
        cls.tents = Category.objects.create(name='Tents', slug='tents', parent=cls.outdoor)
        cls.tent = _product('tent', '200', category=cls.tents)
        cls.stove = _product('stove', '50', category=cls.outdoor)
        cls.mug = _product('mug', '10')
        cls.summer = Collection.objects.create(name='Summer', slug='summer')
        cls.summer.products.add(cls.tent, cls.mug)
        cls.mug.tags.add('kitchen')
        cls.colour = Attribute.objects.create(name='Colour', slug='colour')
        cls.red = AttributeValue.objects.create(attribute=cls.colour, name='Red', slug='red')
        cls.blue = AttributeValue.objects.create(attribute=cls.colour, name='Blue', slug='blue')
        ProductAttribute.objects.create(product=cls.tent, attribute=cls.colour).values.add(cls.red)
        ProductAttribute.objects.create(product=cls.mug, attribute=cls.colour).values.add(cls.blue)

    def test_a_category_lists_its_subtree(self):
        self.assertEqual(sorted(_slugs(_narrow('category=outdoor'))), ['stove', 'tent'])
        self.assertEqual(_slugs(_narrow('category=tents')), ['tent'])
        self.assertEqual(_slugs(_narrow('category=nowhere')), [])

    def test_collection_tag_and_price(self):
        self.assertEqual(sorted(_slugs(_narrow('collection=summer'))), ['mug', 'tent'])
        result = _narrow('tag=kitchen')
        self.assertEqual(_slugs(result), ['mug'])
        self.assertEqual(sorted(_slugs(_narrow('price_min=20&price_max=100'))), ['stove'])
        self.assertEqual(len(_slugs(_narrow('price_min=abc'))), 3)  # unreadable: ignored

    def test_attribute_values_filter_and_describe_the_facets(self):
        result = _narrow('attr_colour=red,blue')
        self.assertEqual(sorted(_slugs(result)), ['mug', 'tent'])
        self.assertEqual(_slugs(_narrow('attr_colour=red')), ['tent'])
        facet = next(f for f in result.attribute_facets if f['attr'].slug == 'colour')
        self.assertEqual({v.slug for v in facet['values']}, {'red', 'blue'})
        self.assertEqual(facet['selected'], {'red', 'blue'})

    def test_sorts(self):
        self.assertEqual(_slugs(_narrow('sort=price_asc')), ['mug', 'stove', 'tent'])
        self.assertEqual(_slugs(_narrow('sort=price_desc')), ['tent', 'stove', 'mug'])
        self.assertEqual(_slugs(_narrow('sort=name')), ['mug', 'stove', 'tent'])
        self.assertEqual(_narrow('sort=bogus').sort, 'for_you')
        self.assertIn('price_asc', [key for key, _label in _narrow().sorts])

    def test_ties_keep_one_order_so_pages_never_repeat_or_skip(self):
        # Postgres may return rows that tie on the sort key in any order, and a
        # different order for each LIMIT/OFFSET: the product id breaks the tie.
        for key in ('price_asc', 'name', 'for_you'):
            order = list(_narrow(f'sort={key}').queryset.query.order_by)
            self.assertEqual(order[-1], 'pk', key)

    def test_an_app_narrows_and_describes_through_the_hook(self):
        def only_mugs(value, params, surface, **kw):
            if params.get('kind') == 'mug':
                value['queryset'] = value['queryset'].filter(slug='mug')
                value['chosen']['kind'] = ['mug']
            value['facets'].append({'key': 'kind', 'label': 'Kind', 'options': []})
            value['sorts'].append(('kind', 'Kind', ('slug',)))
            return value

        previous = list(hook_registry._handlers.get(MorpheusEvents.LISTING_FACETS, []))
        self.addCleanup(
            hook_registry._handlers.__setitem__, MorpheusEvents.LISTING_FACETS, previous
        )
        hook_registry.register(MorpheusEvents.LISTING_FACETS, only_mugs, priority=99)

        result = _narrow('kind=mug&sort=kind')
        self.assertEqual(_slugs(result), ['mug'])
        self.assertEqual(result.chosen, {'kind': ['mug']})
        self.assertIn('kind', [f['key'] for f in result.facets])
        self.assertIn(('kind', 'Kind'), result.sorts)
