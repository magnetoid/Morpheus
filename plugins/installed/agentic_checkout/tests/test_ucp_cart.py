"""An agent hands its cart to the shopper's own browser (UCP cart, R15, v0.237.0).

UCP's cart capability (`dev.ucp.shopping.cart`, spec 2026-08-25) lets an agent
build a cart with `create_cart` and send the buyer to the store with the cart's
`continue_url`. The store answers both MCP tools on its cart server and claims
the capability in `/.well-known/ucp`; the link moves the agent's cart into the
visitor's own cart once, and the agent can no longer reach it.
"""

from __future__ import annotations

import json
from decimal import Decimal

from django.core.cache import cache
from django.test import Client, TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.customers.models import Customer
from plugins.installed.orders.models import Cart, CartItem

CART = '/mcp/cart/v1/'
META = {'ucp-agent': {'profile': 'https://agent.example/profile'}}


def _rpc(name, arguments):
    return json.dumps(
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'tools/call',
            'params': {'name': name, 'arguments': arguments},
        }
    )


def _public(on=True):
    from plugins.models import PluginConfig
    from plugins.registry import app_registry

    PluginConfig.objects.update_or_create(
        plugin_name='agent_mcp', defaults={'config': {'public_storefront_mcp': on}}
    )
    app_registry.get('agent_mcp')._config_cache = None


class UcpCartTests(TestCase):
    def setUp(self):
        cache.clear()
        _public()
        self.addCleanup(_public, False)
        self.lamp = Product.objects.create(
            name='Lamp',
            slug='lamp',
            sku='LAMP-1',
            price=Money(Decimal('12.50'), 'EUR'),
            product_type='simple',
            status='active',
        )
        self.agent = Client()

    def _call(self, name, arguments):
        body = self.agent.post(CART, _rpc(name, arguments), content_type='application/json').json()
        self.assertNotIn('error', body, body)
        result = body['result']
        self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        return result['structuredContent']

    def _create(self, *lines):
        cart = {'line_items': [{'item': {'id': i}, 'quantity': q} for i, q in lines]}
        return self._call('create_cart', {'meta': META, 'cart': cart})

    def test_create_cart_answers_in_the_specs_shape(self):
        cart = self._create(('LAMP-1', 2))
        self.assertEqual(cart['ucp']['version'], '2026-08-25')
        self.assertEqual(cart['ucp']['status'], 'success')
        self.assertIn('dev.ucp.shopping.cart', cart['ucp']['capabilities'])
        self.assertEqual(cart['currency'], 'EUR')
        [line] = cart['line_items']
        self.assertEqual(line['item'], {'id': 'LAMP-1', 'title': 'Lamp', 'price': 1250})
        self.assertEqual(line['quantity'], 2)
        totals = {t['type']: t['amount'] for t in cart['totals']}
        self.assertEqual(totals['subtotal'], 2500)
        self.assertEqual(totals['total'], 2500)
        self.assertIn('/acp/continue/', cart['continue_url'])
        self.assertTrue(cart['continue_url'].startswith('http'))
        self.assertTrue(cart['expires_at'])

    def test_a_product_id_from_the_shop_tools_works_too(self):
        cart = self._create((str(self.lamp.pk), 1))
        self.assertEqual(len(cart['line_items']), 1)

    def test_an_unknown_item_is_a_message_not_a_line(self):
        cart = self._create(('NOPE', 1))
        self.assertEqual(cart['line_items'], [])
        self.assertTrue(any(m['type'] == 'error' for m in cart['messages']))

    def test_get_cart_reads_it_back_and_an_unknown_one_is_not_found(self):
        made = self._create(('LAMP-1', 1))
        again = self._call('get_cart', {'meta': META, 'id': made['id']})
        self.assertEqual(again['id'], made['id'])
        self.assertEqual(again['line_items'][0]['quantity'], 1)
        missing = self._call(
            'get_cart', {'meta': META, 'id': '00000000-0000-0000-0000-000000000000'}
        )
        self.assertEqual(missing['ucp']['status'], 'error')
        self.assertEqual(missing['messages'][0]['code'], 'not_found')

    def test_an_ordinary_shoppers_cart_cannot_be_read_by_its_id(self):
        theirs = Cart.objects.create(session_key='someone')
        CartItem.objects.create(
            cart=theirs, product=self.lamp, quantity=1, unit_price=self.lamp.price
        )
        missing = self._call('get_cart', {'meta': META, 'id': str(theirs.pk)})
        self.assertEqual(missing['ucp']['status'], 'error')

    def _path(self, url):
        return url[url.index('/acp/continue/') :]

    def test_the_link_puts_the_cart_in_the_visitors_own_cart_once(self):
        made = self._create(('LAMP-1', 2))
        shopper = Client()
        r = shopper.get(self._path(made['continue_url']))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r['Location'], '/cart/')
        theirs = Cart.objects.get(session_key=shopper.session.session_key, customer=None)
        self.assertEqual(theirs.items.get().quantity, 2)
        # The agent no longer reaches it, and a second visitor gets nothing.
        gone = self._call('get_cart', {'meta': META, 'id': made['id']})
        self.assertEqual(gone['ucp']['status'], 'error')
        other = Client()
        self.assertEqual(other.get(self._path(made['continue_url'])).status_code, 302)
        self.assertFalse(
            CartItem.objects.filter(cart__session_key=other.session.session_key).exists()
        )

    def test_a_signed_in_shopper_keeps_their_own_lines_too(self):
        user = Customer.objects.create_user(
            email='buyer@example.com', username='buyer', password='x'
        )
        mug = Product.objects.create(
            name='Mug',
            slug='mug',
            sku='MUG-1',
            price=Money(Decimal('5.00'), 'EUR'),
            status='active',
        )
        own = Cart.objects.create(customer=user)
        CartItem.objects.create(cart=own, product=mug, quantity=1, unit_price=mug.price)
        made = self._create(('LAMP-1', 1))
        shopper = Client()
        shopper.force_login(user)
        shopper.get(self._path(made['continue_url']))
        names = sorted(i.product.slug for i in Cart.objects.get(customer=user).items.all())
        self.assertEqual(names, ['lamp', 'mug'])

    def test_the_cart_page_finds_the_handed_over_cart(self):
        made = self._create(('LAMP-1', 1))
        shopper = Client()
        shopper.get(self._path(made['continue_url']))
        self.assertEqual(shopper.session['cart_id'], made['id'])

    def test_lines_join_the_cart_this_browser_already_has(self):
        mug = Product.objects.create(
            name='Mug',
            slug='mug',
            sku='MUG-1',
            price=Money(Decimal('5.00'), 'EUR'),
            status='active',
        )
        shopper = Client()
        own = Cart.objects.create(session_key='browser')
        CartItem.objects.create(cart=own, product=mug, quantity=1, unit_price=mug.price)
        session = shopper.session
        session['cart_id'] = str(own.pk)
        session.save()
        made = self._create(('LAMP-1', 1))
        shopper.get(self._path(made['continue_url']))
        self.assertEqual(shopper.session['cart_id'], str(own.pk))
        self.assertEqual(sorted(i.product.slug for i in own.items.all()), ['lamp', 'mug'])

    def test_a_cart_in_another_currency_is_refused_and_the_link_stays_good(self):
        mug = Product.objects.create(
            name='Mug',
            slug='mug',
            sku='MUG-1',
            price=Money(Decimal('5.00'), 'USD'),
            status='active',
        )
        shopper = Client()
        own = Cart.objects.create(session_key='browser')
        CartItem.objects.create(cart=own, product=mug, quantity=1, unit_price=mug.price)
        session = shopper.session
        session['cart_id'] = str(own.pk)
        session.save()
        made = self._create(('LAMP-1', 1))
        shopper.get(self._path(made['continue_url']))
        self.assertEqual([i.product.slug for i in own.items.all()], ['mug'])
        still = self._call('get_cart', {'meta': META, 'id': made['id']})
        self.assertEqual(still['ucp']['status'], 'success')

    def test_a_signed_in_shopper_gets_their_own_prices(self):
        from unittest import mock

        user = Customer.objects.create_user(email='b2@example.com', username='b2', password='x')
        made = self._create(('LAMP-1', 1))
        shopper = Client()
        shopper.force_login(user)
        with mock.patch('plugins.installed.orders.services.reprice_for_customer') as reprice:
            shopper.get(self._path(made['continue_url']))
        reprice.assert_called_once()
        self.assertEqual(reprice.call_args.args[1], user)

    def test_a_forged_link_changes_nothing(self):
        r = Client().get('/acp/continue/not-a-token/')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Cart.objects.count(), 0)

    def test_the_profile_claims_the_cart_capability(self):
        ucp = Client().get('/.well-known/ucp').json()['ucp']
        [entry] = ucp['capabilities']['dev.ucp.shopping.cart']
        self.assertEqual(entry['version'], '2026-08-25')
        self.assertTrue(entry['spec'].startswith('https://ucp.dev/2026-08-25/'))
        self.assertTrue(entry['schema'].endswith('/schemas/shopping/cart.json'))
        service = ucp['services']['dev.ucp.shopping'][0]
        self.assertTrue(service['schema'].endswith('/services/shopping/mcp.openrpc.json'))

    def test_linda_is_never_offered_the_ucp_tools(self):
        from types import SimpleNamespace

        from core.assistant.gates import linda_tool

        for name in ('create_cart', 'get_cart'):
            self.assertFalse(linda_tool(SimpleNamespace(name=name)), name)
