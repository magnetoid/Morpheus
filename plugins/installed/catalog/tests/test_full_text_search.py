"""A shopper's words find products by one rule, accents and all (R16, v0.238.0).

Before: `/products/?q=` matched product names only through ai_assistant's hybrid
ranker, so with that app off it found nothing but book metafields and an exact SKU;
`narrow` then sorted the results newest first; and the ranker answered a search with
no match by showing featured products. GraphQL and the shop tool each had their own
matching. Now every product keeps a folded copy of its text (and, on Postgres, a
weighted search vector with a GIN index), and `catalog.search.fulltext.search` is the
one function the shop, GraphQL and the agents' shop tool call.
"""

from __future__ import annotations

import json
import unittest
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import Client, TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Category, Product
from plugins.installed.catalog.search.fulltext import fold, search

_ON_POSTGRES = connection.vendor == 'postgresql'


def _product(slug, name, **kw):
    fields = {
        'name': name,
        'slug': slug,
        'sku': f'SKU-{slug}',
        'price': Money(Decimal('10.00'), 'EUR'),
        'product_type': 'simple',
        'status': 'active',
    }
    fields.update(kw)
    return Product.objects.create(**fields)


def _slugs(qs):
    return [p.slug for p in qs]


class FoldTests(TestCase):
    def test_case_accents_and_serbian_letters_fold(self):
        self.assertEqual(fold('Đoković ČAJ šuma'), 'djokovic caj suma')
        self.assertEqual(fold('Ћирилица Љубав'), 'cirilica ljubav')
        self.assertEqual(fold('  Crème   Brûlée '), 'creme brulee')


class SearchTests(TestCase):
    def setUp(self):
        lights = Category.objects.create(name='Lighting', slug='lighting')
        self.lamp = _product('desk-lamp', 'Desk Lamp', sku='LMP-7', category=lights)
        self.table = _product(
            'oak-table', 'Oak Table', description='<p>Room for a <b>lamp</b> and books.</p>'
        )
        self.choc = _product('cokolada', 'Čokolada s lješnjacima')
        self.draft = _product('draft-lamp', 'Draft Lamp', status='draft')

    def _find(self, q):
        return search(Product.objects.shoppable(), q).order_by('-search_rank', 'name')

    def test_a_save_keeps_the_folded_text(self):
        self.lamp.refresh_from_db()
        for part in ('desk lamp', 'lmp-7', 'lighting'):
            self.assertIn(part, self.lamp.search_text)

    def test_words_prefixes_and_accents_match(self):
        self.assertEqual(_slugs(self._find('desk lamp')), ['desk-lamp'])
        self.assertIn('desk-lamp', _slugs(self._find('lam')))
        self.assertEqual(_slugs(self._find('cokolada')), ['cokolada'])
        self.assertEqual(_slugs(self._find('ČOKOLADA lješ')), ['cokolada'])
        self.assertEqual(_slugs(self._find('desk chair')), [])

    def test_a_name_match_ranks_above_a_description_match(self):
        self.assertEqual(_slugs(self._find('lamp')), ['desk-lamp', 'oak-table'])

    def test_an_exact_sku_matches(self):
        self.assertEqual(_slugs(self._find('lmp-7')), ['desk-lamp'])

    def test_an_edit_is_found_at_once(self):
        self.table.name = 'Walnut Desk'
        self.table.save()
        self.assertIn('oak-table', _slugs(self._find('walnut')))

    def test_nothing_typed_finds_nothing(self):
        self.assertEqual(_slugs(self._find('  !! ')), [])

    def test_a_book_is_found_by_its_author(self):
        from plugins.installed.book_product.models import BookProduct

        book = _product('dune', 'Dune', product_type='simple')
        BookProduct.objects.create(product=book, author='Frank Herbert', series='Dune Chronicles')
        self.assertEqual(_slugs(self._find('herbert')), ['dune'])


class ShopPageTests(TestCase):
    def setUp(self):
        _product('desk-lamp', 'Desk Lamp')
        _product('oak-table', 'Oak Table', description='<p>Room for a lamp.</p>')
        _product('star', 'Star Product', is_featured=True)

    def test_the_shop_finds_names_without_the_ai_ranker(self):
        with mock.patch(
            'plugins.installed.ai_assistant.services.search.hybrid_search', return_value=[]
        ):
            body = Client().get('/products/', {'q': 'lamp'}).content.decode()
        self.assertIn('/products/desk-lamp/', body)
        # Best match first: the name match before the description match.
        self.assertLess(body.index('/products/desk-lamp/'), body.index('/products/oak-table/'))

    def test_no_match_shows_no_products(self):
        body = Client().get('/products/', {'q': 'zzzqqq'}).content.decode()
        self.assertNotIn('/products/star/', body)

    def test_the_semantic_ranker_shows_nothing_for_nothing(self):
        from plugins.installed.ai_assistant.services.search import hybrid_search

        self.assertEqual(hybrid_search('zzzqqq'), [])


class OtherDoorsTests(TestCase):
    def setUp(self):
        _product('cokolada', 'Čokolada')

    def test_graphql_search_folds_accents(self):
        query = '{ products(search: "cokol") { slug } }'
        data = (
            Client()
            .post('/graphql/', json.dumps({'query': query}), content_type='application/json')
            .json()
        )
        self.assertEqual([p['slug'] for p in data['data']['products']], ['cokolada'])

    def test_the_shop_tool_folds_accents(self):
        from plugins.installed.catalog.shopper_tools import shop_search_products_tool

        out = shop_search_products_tool.invoke({'query': 'cokolada'}).output
        self.assertEqual([p['slug'] for p in out['products']], ['cokolada'])

    def test_the_shop_tool_lists_a_cross_listed_product_once(self):
        from plugins.installed.catalog.shopper_tools import shop_search_products_tool

        food = Category.objects.create(name='Food', slug='food')
        sweets = Category.objects.create(name='Sweets', slug='sweets', parent=food)
        nuts = Category.objects.create(name='Nuts', slug='nuts', parent=food)
        product = Product.objects.get(slug='cokolada')
        product.category = food
        product.save()
        product.additional_categories.add(sweets, nuts)
        out = shop_search_products_tool.invoke({'query': 'cokolada', 'category': 'food'}).output
        self.assertEqual([p['slug'] for p in out['products']], ['cokolada'])


class _ReplicaReadsRouter:
    """Sends every read to a replica that lags: here, one that does not exist."""

    def db_for_read(self, model, **hints):
        return 'replica'

    def db_for_write(self, model, **hints):
        return 'default'


class PrimaryReadsTests(TestCase):
    def test_the_words_are_read_from_the_primary(self):
        from django.test import override_settings

        from plugins.installed.catalog.models import ProductVariant
        from plugins.installed.catalog.search.fulltext import refresh

        product = _product('desk-lamp', 'Desk Lamp')
        ProductVariant.objects.create(product=product, name='Brass', sku='BRASS-9')
        Product.objects.filter(pk=product.pk).update(search_text='')
        with override_settings(DATABASE_ROUTERS=[f'{__name__}._ReplicaReadsRouter']):
            refresh(product)
        text = Product.objects.get(pk=product.pk).search_text
        self.assertIn('brass-9', text)
        self.assertIn('brass', text)


@unittest.skipUnless(_ON_POSTGRES, 'the search vector and its index exist on Postgres only')
class PostgresVectorTests(TestCase):
    def test_ids_another_engine_adds_come_after_every_match(self):
        match = _product('grimms-fairy-tales', "Grimm's Fairy Tales")
        # Holds one of the two words many times, so ts_rank alone scores it higher.
        near = _product('fairy-lore', 'Fairy Fairy Fairy', short_description='fairy ' * 40)
        found = search(Product.objects.all(), 'grimms fairy', also=[near.pk])
        ordered = list(found.order_by('-search_rank', '-created_at').values_list('slug', flat=True))
        self.assertEqual(ordered, ['grimms-fairy-tales', 'fairy-lore'])
        self.assertEqual(found.get(pk=near.pk).search_rank, 0.0)
        self.assertGreater(found.get(pk=match.pk).search_rank, 0.0)

    def test_the_vector_is_stored_and_indexed(self):
        _product('desk-lamp', 'Desk Lamp')
        self.assertIsNotNone(Product.objects.get(slug='desk-lamp').search_vector)
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT indexdef FROM pg_indexes WHERE tablename = 'catalog_product' "
                "AND indexname = 'catalog_product_search_gin'"
            )
            [(indexdef,)] = cursor.fetchall()
        self.assertIn('gin', indexdef.lower())
