"""A product sold by quote makes no price claim: no offer in its markup, no row in any
shopping feed, and the API says so (v0.228.0)."""

from __future__ import annotations

import importlib

from django.test import TestCase
from djmoney.money import Money

from core.quote_only import without_by_quote
from plugins.installed.catalog.models import Product
from plugins.installed.quote_requests.selling import mark
from plugins.installed.seo.services import product_jsonld

FEEDS = [
    'plugins.installed.google_shopping.services.feed',
    'plugins.installed.meta_commerce.services.feed',
    'plugins.installed.pinterest_commerce.services.feed',
    'plugins.installed.snapchat_commerce.services.feed',
    'plugins.installed.tiktok_commerce.services.feed',
    'plugins.installed.microsoft_commerce.services.feed',
]


class SoldByQuoteMarkupTests(TestCase):
    def setUp(self):
        self.chamber = Product.objects.create(
            name='Oxy chamber', slug='oxy-chamber', sku='OXY', status='active',
            price=Money(7777, 'USD'),
        )  # fmt: skip
        self.mug = Product.objects.create(
            name='Mug', slug='mug', sku='MUG', status='active', price=Money(8, 'USD')
        )
        mark(self.chamber, True)

    def test_no_offer_in_the_markup(self):
        node = product_jsonld({'slug': 'oxy-chamber'}, model=self.chamber)
        self.assertNotIn('offers', node)
        self.assertEqual(node['name'], 'Oxy chamber')
        self.assertIn('offers', product_jsonld({'slug': 'mug'}, model=self.mug))

    def test_no_feed_lists_it(self):
        for path in FEEDS:
            with self.subTest(feed=path):
                rows = list(importlib.import_module(path)._active_products())
                self.assertIn(self.mug, rows)
                self.assertNotIn(self.chamber, rows)

    def test_the_helper(self):
        rows = list(without_by_quote(Product.objects.shoppable()))
        self.assertEqual(rows, [self.mug])

    def test_the_api_says_so(self):
        from api.schema import get_schema

        query = '{ product(slug: "%s") { soldByQuote } }'
        for slug, expected in (('oxy-chamber', True), ('mug', False)):
            result = get_schema().execute_sync(query % slug)
            self.assertIsNone(result.errors)
            self.assertEqual(result.data['product']['soldByQuote'], expected)

    def test_no_price_in_search_suggestions_or_related_cards(self):
        from django.test import RequestFactory

        from plugins.installed.catalog.shopper_price import shown_price

        self.assertIsNone(shown_price(self.chamber))
        self.assertIsNotNone(shown_price(self.mug))
        data = self.client.get('/api/quick-search/', {'q': 'oxy'}).json()
        for row in data.get('results') or []:
            if row['slug'] == 'oxy-chamber':
                self.assertFalse(row['price'])
        from plugins.installed.storefront.views.catalog import _related_products

        for row in _related_products('mug', request=RequestFactory().get('/')):
            if row['slug'] == 'oxy-chamber':
                self.assertIsNone(row['price'])

    def test_the_book_markup_has_no_price(self):
        html = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertNotIn('7777', html)
