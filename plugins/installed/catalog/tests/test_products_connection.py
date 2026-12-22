"""GraphQL lists the whole catalogue a page at a time, with the shop's filters (R11, v0.233.0).

``products`` stops at 100 and filters only by category. ``productsConnection`` pages with
cursors and narrows through the same rule as the shop's product list (catalog/listing.py).
"""

from __future__ import annotations

import json
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import (
    Attribute,
    AttributeValue,
    Category,
    Product,
    ProductAttribute,
)

QUERY = """
query($first: Int, $after: String, $sort: String, $filter: ProductListingFilter,
      $expand: String) {
  productsConnection(first: $first, after: $after, sort: $sort, filter: $filter,
                     expandFacet: $expand) {
    totalCount
    edges { cursor node { slug } }
    pageInfo { hasNextPage hasPreviousPage startCursor endCursor }
    facets { key label lazy options { value label count selected } }
    sorts { key label }
  }
}
"""


def _product(slug, price, **kw):
    return Product.objects.create(
        name=slug.title(), slug=slug, sku=slug.upper(), status='active',
        price=Money(Decimal(price), 'USD'), **kw,
    )  # fmt: skip


class ProductsConnectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.outdoor = Category.objects.create(name='Outdoor', slug='outdoor')
        for i in range(7):
            _product(f'item-{i}', str(10 + i), category=cls.outdoor if i % 2 else None)
        _product('tour', '99', product_type='service')
        colour = Attribute.objects.create(name='Colour', slug='colour')
        red = AttributeValue.objects.create(attribute=colour, name='Red', slug='red')
        pa = ProductAttribute.objects.create(
            product=Product.objects.get(slug='item-2'), attribute=colour
        )
        pa.values.add(red)

    def setUp(self):
        cache.clear()

    def _ask(self, **variables):
        response = self.client.post(
            '/graphql/',
            json.dumps({'query': QUERY, 'variables': variables}),
            content_type='application/json',
        )
        body = response.json()
        self.assertNotIn('errors', body, body.get('errors'))
        return body['data']['productsConnection']

    def test_pages_walk_the_whole_catalogue_once(self):
        seen, after = [], None
        for _ in range(10):
            page = self._ask(first=3, after=after, sort='name')
            seen += [e['node']['slug'] for e in page['edges']]
            self.assertEqual(page['totalCount'], 7)
            if not page['pageInfo']['hasNextPage']:
                break
            after = page['pageInfo']['endCursor']
        self.assertEqual(seen, [f'item-{i}' for i in range(7)])
        self.assertNotIn('tour', seen)

    def test_page_info(self):
        first = self._ask(first=3, sort='name')
        self.assertTrue(first['pageInfo']['hasNextPage'])
        self.assertFalse(first['pageInfo']['hasPreviousPage'])
        self.assertEqual(first['pageInfo']['endCursor'], first['edges'][-1]['cursor'])
        second = self._ask(first=3, after=first['pageInfo']['endCursor'], sort='name')
        self.assertTrue(second['pageInfo']['hasPreviousPage'])

    def test_filters_and_sort(self):
        page = self._ask(filter={'category': 'outdoor'}, sort='price_desc')
        self.assertEqual([e['node']['slug'] for e in page['edges']], ['item-5', 'item-3', 'item-1'])
        page = self._ask(filter={'priceMin': '14', 'priceMax': '15'}, sort='name')
        self.assertEqual([e['node']['slug'] for e in page['edges']], ['item-4', 'item-5'])
        page = self._ask(filter={'choices': [{'key': 'attr_colour', 'values': ['red']}]})
        self.assertEqual([e['node']['slug'] for e in page['edges']], ['item-2'])
        self.assertIn('price_asc', [s['key'] for s in page['sorts']])

    def test_attribute_facets_are_described(self):
        page = self._ask(filter={'choices': [{'key': 'attr_colour', 'values': ['red']}]})
        facet = next(f for f in page['facets'] if f['key'] == 'attr_colour')
        self.assertEqual(facet['label'], 'Colour')
        self.assertEqual(facet['options'], [
            {'value': 'red', 'label': 'Red', 'count': None, 'selected': True},
        ])  # fmt: skip

    def test_first_is_clamped_and_a_bad_cursor_starts_over(self):
        self.assertEqual(len(self._ask(first=0)['edges']), 1)
        self.assertEqual(len(self._ask(first=500)['edges']), 7)
        page = self._ask(first=2, after='not-a-cursor', sort='name')
        self.assertEqual(page['edges'][0]['node']['slug'], 'item-0')


class BookFacetConnectionTests(TestCase):
    """An app's filters (the book app's) come through the same seam as on the shop."""

    @classmethod
    def setUpTestData(cls):
        from plugins.installed.book_product.models import BookProduct, Genre

        mystery = Genre.objects.create(name='Mystery', slug='mystery')
        for slug, author in (('murder', 'Agatha Christie'), ('verses', 'Emily Dickinson')):
            book = BookProduct.objects.create(
                product=_product(slug, '9'), author=author, page_count=200
            )
            if slug == 'murder':
                book.genres.add(mystery)

    def setUp(self):
        cache.clear()

    def _ask(self, **variables):
        response = self.client.post(
            '/graphql/',
            json.dumps({'query': QUERY, 'variables': variables}),
            content_type='application/json',
        )
        body = response.json()
        self.assertNotIn('errors', body, body.get('errors'))
        return body['data']['productsConnection']

    def test_a_book_facet_narrows_and_a_lazy_one_expands(self):
        page = self._ask(filter={'choices': [{'key': 'genre', 'values': ['mystery']}]})
        self.assertEqual([e['node']['slug'] for e in page['edges']], ['murder'])
        genre = next(f for f in page['facets'] if f['key'] == 'genre')
        self.assertTrue(any(o['value'] == 'mystery' and o['selected'] for o in genre['options']))

        author = next(f for f in self._ask()['facets'] if f['key'] == 'author')
        self.assertTrue(author['lazy'])
        expanded = self._ask(expand='author')
        author = next(f for f in expanded['facets'] if f['key'] == 'author')
        self.assertFalse(author['lazy'])
        self.assertEqual(
            sorted(o['label'] for o in author['options']), ['Agatha Christie', 'Emily Dickinson']
        )
