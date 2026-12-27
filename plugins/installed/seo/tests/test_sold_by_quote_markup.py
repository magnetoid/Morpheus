"""A product sold by quote makes no price claim: no offer in its markup, no row in any
shopping feed, and the API says so (v0.228.0)."""

from __future__ import annotations

import importlib

from django.http import QueryDict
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

    def test_the_files_for_ai_tools_say_it_is_by_quote(self):
        page = self.client.get('/md/products/oxy-chamber').content.decode()
        self.assertIn('Price: on request', page)
        self.assertNotIn('7777', page)
        for path in ('/llms.txt', '/llms-full.txt'):
            text = self.client.get(path).content.decode()
            self.assertIn('oxy-chamber', text)
            self.assertNotIn('7777', text)

    def test_a_shopper_reads_no_price_over_the_api(self):
        from django.core.cache import cache

        cache.clear()
        query = '{ product(slug: "%s") { price { amount } compareAtPrice { amount } } }'
        Product.objects.filter(pk=self.chamber.pk).update(compare_at_price=Money(8888, 'USD'))
        body = {'query': query % 'oxy-chamber'}
        row = self.client.post('/graphql/', body, content_type='application/json').json()
        self.assertEqual(row['data']['product'], {'price': {'amount': '0'}, 'compareAtPrice': None})
        body = {'query': query % 'mug'}
        row = self.client.post('/graphql/', body, content_type='application/json').json()
        self.assertEqual(row['data']['product']['price'], {'amount': '8.00'})

    def test_a_guide_price_is_named_as_one(self):
        from django.core.cache import cache

        from plugins.registry import app_registry

        quotes = app_registry.get('quote_requests')
        self.addCleanup(quotes.invalidate_config_cache)
        quotes.set_config('show_prices', True)
        cache.clear()
        self.assertIn(
            'Guide price: 7777', self.client.get('/md/products/oxy-chamber').content.decode()
        )
        self.assertIn('guide price 7777', self.client.get('/llms-full.txt').content.decode())
        body = {'query': '{ product(slug: "oxy-chamber") { soldByQuote price { amount } } }'}
        row = self.client.post('/graphql/', body, content_type='application/json').json()
        self.assertEqual(
            row['data']['product'], {'soldByQuote': True, 'price': {'amount': '7777.00'}}
        )
        self.assertNotIn('offers', product_jsonld({'slug': 'oxy-chamber'}, model=self.chamber))
        self.assertNotIn(self.chamber, list(without_by_quote(Product.objects.shoppable())))
        # A variable product keeps 0 on itself: the guide is its cheapest edition.
        from plugins.installed.catalog.models import ProductVariant

        Product.objects.filter(pk=self.chamber.pk).update(product_type='variable', price=0)
        ProductVariant.objects.create(
            product=self.chamber, name='Large', sku='OXY-L', price=Money(6100, 'USD')
        )
        page = self.client.get('/md/products/oxy-chamber').content.decode()
        self.assertIn('Guide price: 6100', page)

    def test_no_other_field_or_door_tells_it(self):
        from django.core.cache import cache

        from plugins.installed.affiliates.widgets import serialize_product
        from plugins.installed.catalog.listing import narrow

        cache.clear()
        Product.objects.filter(pk=self.chamber.pk).update(
            compare_at_price=Money(8888, 'USD'), localized_prices={'EUR': '7100'}
        )
        chamber = Product.objects.get(pk=self.chamber.pk)
        fields = 'isOnSale discountPercentage localizedPrices lowestPriorPrice { amount }'
        body = {'query': f'{{ product(slug: "oxy-chamber") {{ {fields} }} }}'}
        row = self.client.post('/graphql/', body, content_type='application/json').json()
        self.assertEqual(
            row['data']['product'],
            {
                'isOnSale': False,
                'discountPercentage': 0,
                'localizedPrices': {},
                'lowestPriorPrice': None,
            },
        )
        self.assertNotIn('7777', self.client.get('/v1/products/').content.decode())
        self.assertEqual(serialize_product(chamber, 'ref')['price'], '')
        listing = narrow(Product.objects.shoppable(), QueryDict('price_min=5000'))
        self.assertNotIn(chamber, list(listing.queryset))

    def test_the_product_page_still_reports_the_view(self):
        from plugins.installed.tracking.services.event_mapping import view_item

        for seen in (self.chamber, {'id': str(self.chamber.pk), 'name': 'Oxy', 'price': None}):
            _, params = view_item(seen)
            self.assertEqual(len(params['items']), 1)
            self.assertNotIn('value', params)
            self.assertNotIn('price', params['items'][0])
        self.assertEqual(view_item(self.mug)[1]['value'], 8.0)

    def test_the_analytics_item_has_none(self):
        from plugins.installed.tracking.services.event_mapping import _product_item

        self.assertNotIn('price', _product_item(self.chamber))
        self.assertEqual(_product_item(self.mug)['price'], 8.0)
        # A quote's own order was priced: that is what was sold.
        self.assertEqual(_product_item(self.chamber, unit_price=Money(7000, 'USD'))['price'], 7000)

    def test_the_book_markup_has_no_price(self):
        html = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertNotIn('7777', html)
