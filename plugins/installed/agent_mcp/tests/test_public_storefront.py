"""An AI shopping agent reads the shop and fills a cart without a token (R14, v0.236.0).

The storefront and cart MCP servers listed their tools to anyone but ran none
without a token, and what they ran were the merchant's tools: drafts, vendors,
stock per warehouse and sales. While the store switches `public_storefront_mcp`
on, an anonymous caller runs only the shopper's tools (`shop.*`, and on the cart
server the cart tools), at a per-address or per-verified-agent rate. Tokens keep
everything they had.
"""

from __future__ import annotations

import json
from decimal import Decimal
from types import SimpleNamespace

from django.core.cache import cache
from django.test import Client, TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product

STOREFRONT = '/mcp/storefront/v1/'
CART = '/mcp/cart/v1/'
CHECKOUT = '/mcp/checkout/v1/'
_E_AUTH = -32001


def _rpc(method, params=None):
    return json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})


def _forget_settings():
    from plugins.registry import app_registry

    app_registry.get('agent_mcp')._config_cache = None


def _settings(**config):
    from plugins.models import PluginConfig

    PluginConfig.objects.update_or_create(plugin_name='agent_mcp', defaults={'config': config})
    _forget_settings()


def _product(slug, **kw):
    fields = {
        'name': slug.replace('-', ' ').title(),
        'slug': slug,
        'sku': f'SECRET-{slug}',
        'price': Money(Decimal('12.50'), 'EUR'),
        'product_type': 'simple',
        'status': 'active',
        'short_description': '<p>A <strong>good</strong> one.</p>',
    }
    fields.update(kw)
    return Product.objects.create(**fields)


class PublicShopperMcpTests(TestCase):
    def setUp(self):
        cache.clear()
        _forget_settings()
        self.addCleanup(_forget_settings)
        self.client = Client()
        _product('lamp')
        _product('draft-lamp', status='draft')
        _product('lamp-tour', product_type='service')

    def _call(self, name, arguments=None, url=STOREFRONT, **headers):
        r = self.client.post(
            url,
            _rpc('tools/call', {'name': name, 'arguments': arguments or {}}),
            content_type='application/json',
            **headers,
        )
        return r.json()

    def _output(self, body):
        self.assertNotIn('error', body, body)
        return json.loads(body['result']['content'][0]['text'])

    def test_off_by_default_an_anonymous_call_needs_a_token(self):
        body = self._call('shop.search_products', {'query': 'lamp'})
        self.assertEqual(body['error']['code'], _E_AUTH)

    def test_on_a_shopper_searches_what_the_shop_sells(self):
        _settings(public_storefront_mcp=True)
        out = self._output(self._call('shop.search_products', {'query': 'lamp'}))
        self.assertEqual([p['slug'] for p in out['products']], ['lamp'])
        product = out['products'][0]
        self.assertEqual(product['price'], {'amount': '12.50', 'currency': 'EUR'})
        self.assertEqual(product['url'], '/products/lamp/')
        self.assertEqual(product['summary'], 'A good one.')
        text = json.dumps(out)
        for secret in ('SECRET-', 'vendor', 'warehouse', 'stock_quantity', 'revenue'):
            self.assertNotIn(secret, text)

    def test_a_draft_is_not_found(self):
        _settings(public_storefront_mcp=True)
        body = self._call('shop.get_product', {'slug': 'draft-lamp'})
        self.assertIn('error', body)
        self.assertEqual(
            self._output(self._call('shop.get_product', {'slug': 'lamp'}))['slug'], 'lamp'
        )

    def test_the_merchants_tools_still_need_a_token(self):
        _settings(public_storefront_mcp=True)
        for name in ('products.search', 'analytics.top_products', 'cms.pages'):
            self.assertEqual(self._call(name)['error']['code'], _E_AUTH, name)

    def test_an_anonymous_caller_is_shown_only_what_it_may_run(self):
        _settings(public_storefront_mcp=True)
        listed = self.client.post(STOREFRONT, _rpc('tools/list'), content_type='application/json')
        names = {t['name'] for t in listed.json()['result']['tools']}
        self.assertEqual(names, {'shop.search_products', 'shop.get_product'})

    def test_a_shopper_builds_a_cart_but_checkout_tools_keep_their_token(self):
        _settings(public_storefront_mcp=True)
        session = self._output(self._call('cart.create', url=CART))
        self.assertTrue(session['id'])
        # The checkout server (which the UCP profile names) opens the cart tools too.
        self.assertTrue(self._output(self._call('cart.create', url=CHECKOUT))['id'])
        buyer = {'session_id': session['id'], 'email': 'a@example.com'}
        refused = self._call('checkout.set_buyer', buyer, url=CHECKOUT)
        self.assertEqual(refused['error']['code'], _E_AUTH)
        self.assertEqual(self._call('cart.create')['error']['code'], _E_AUTH)  # storefront server

    def test_a_shopper_adds_what_it_found_to_a_cart(self):
        _settings(public_storefront_mcp=True)
        found = self._output(self._call('shop.search_products', {'query': 'lamp'}, url=CART))
        session = self._output(self._call('cart.create', url=CART))
        cart = self._output(
            self._call(
                'cart.add_item',
                {'session_id': session['id'], 'product_id': found['products'][0]['product_id']},
                url=CART,
            )
        )
        self.assertEqual(len(cart['line_items']), 1, cart)

    def test_a_product_sold_in_several_forms_lists_them(self):
        from plugins.installed.catalog.models import ProductVariant

        _settings(public_storefront_mcp=True)
        lamp = Product.objects.get(slug='lamp')
        for name in ('Small', 'Large'):
            ProductVariant.objects.create(
                product=lamp, name=name, sku=f'V-{name}', price=Money(Decimal('9.00'), 'EUR')
            )
        out = self._output(self._call('shop.get_product', {'slug': 'lamp'}))
        self.assertEqual(sorted(v['name'] for v in out['variants']), ['Large', 'Small'])
        self.assertTrue(all(v['variant_id'] for v in out['variants']))
        self.assertNotIn('V-Small', json.dumps(out))

    def test_each_address_has_its_own_limit(self):
        _settings(public_storefront_mcp=True, public_mcp_calls_per_minute=2)
        for _ in range(2):
            self._output(self._call('shop.search_products', REMOTE_ADDR='203.0.113.5'))
        limited = self._call('shop.search_products', REMOTE_ADDR='203.0.113.5')
        self.assertIn('rate limited', limited['error']['message'])
        self._output(self._call('shop.search_products', REMOTE_ADDR='203.0.113.6'))

    def test_a_token_still_sees_the_merchants_storefront_tools(self):
        _settings(
            public_storefront_mcp=True,
            public_keys=[{'token': 'tok-read', 'mcp_scopes': ['catalog.read']}],
        )
        listed = self.client.post(
            STOREFRONT,
            _rpc('tools/list'),
            content_type='application/json',
            HTTP_AUTHORIZATION='Bearer tok-read',
        )
        names = {t['name'] for t in listed.json()['result']['tools']}
        self.assertLessEqual({'products.search', 'shop.search_products'}, names)


class LimitBucketTests(TestCase):
    def test_a_verified_agent_is_counted_by_its_name_not_its_address(self):
        from plugins.installed.agent_mcp.middleware import TrustedAgent
        from plugins.installed.agent_mcp.views import _public_bucket

        request = SimpleNamespace(
            trusted_agent=TrustedAgent(agent_id='comet', provider='cloudflare'), META={}
        )
        self.assertEqual(
            _public_bucket(request), ('agent:comet', 'verified_agent_calls_per_minute')
        )

    def test_linda_is_never_offered_the_shoppers_tools(self):
        from core.assistant.gates import linda_tool

        self.assertFalse(linda_tool(SimpleNamespace(name='shop.search_products')))
