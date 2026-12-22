"""A headless shop keeps its cart with a signed cart token, not the store's cookie (R12, v0.234.0).

``addToCart`` answers with ``cartToken``; sent back as ``X-Cart-Token`` it adds to that
cart, reads it and checks it out from a client that keeps no cookie. It opens only an
anonymous cart: once a shopper signs in with it, the cart is theirs and the token stops.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal

from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.orders import cart_tokens
from plugins.installed.orders.models import Cart

ADD = """mutation($p: String!) { addToCart(input: {productId: $p, quantity: 1}) {
  cart { id itemCount cartToken } errors { code message } } }"""
CART = '{ cart { id itemCount } }'
CART_BY_ID = 'query($id: ID!) { cart(id: $id) { id itemCount } }'


class CartTokenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.product = Product.objects.create(
            name='Token Book', slug='token-book', sku='TOK-1', status='active',
            price=Money(Decimal('9'), 'USD'),
        )  # fmt: skip

    def setUp(self):
        cache.clear()

    def gql(self, query, variables=None, client=None, **headers):
        client = client or Client(enforce_csrf_checks=True)
        response = client.post(
            '/graphql/',
            data=json.dumps({'query': query, 'variables': variables or {}}),
            content_type='application/json',
            **{f'HTTP_{k.upper().replace("-", "_")}': v for k, v in headers.items()},
        )
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json(), response

    def _add(self, **headers):
        body, response = self.gql(ADD, {'p': str(self.product.pk)}, **headers)
        self.assertNotIn('errors', body, body)
        self.assertEqual(body['data']['addToCart']['errors'], [])
        return body['data']['addToCart']['cart'], response

    def test_the_token_keeps_one_cart_across_cookieless_requests(self):
        cart, _ = self._add()
        token = cart['cartToken']
        self.assertTrue(token)
        again, _ = self._add(**{'X-Cart-Token': token})
        self.assertEqual(again['id'], cart['id'])
        self.assertEqual(again['itemCount'], 2)
        body, response = self.gql(CART, **{'X-Cart-Token': token})
        self.assertEqual(body['data']['cart']['id'], cart['id'])
        self.assertIn('no-store', response['Cache-Control'])

    def test_without_the_token_another_client_cannot_read_it(self):
        cart, _ = self._add()
        body, _ = self.gql(CART_BY_ID, {'id': cart['id']})
        self.assertIsNone((body.get('data') or {}).get('cart'))
        body, _ = self.gql(CART_BY_ID, {'id': cart['id']}, **{'X-Cart-Token': cart['cartToken']})
        self.assertEqual(body['data']['cart']['itemCount'], 1)

    def test_an_edited_token_or_one_for_another_cart_opens_nothing(self):
        mine, _ = self._add()
        theirs, _ = self._add()
        body, _ = self.gql(CART_BY_ID, {'id': theirs['id']}, **{'X-Cart-Token': mine['cartToken']})
        self.assertIsNone((body.get('data') or {}).get('cart'))
        self.assertIsNone(cart_tokens.cart_id_for(mine['cartToken'][:-3] + 'abc'))

    def test_a_cart_item_is_changed_with_the_token(self):
        cart, _ = self._add()
        item = Cart.objects.get(pk=cart['id']).items.get()
        update = """mutation($i: String!) { updateCartItem(input: {itemId: $i, quantity: 3}) {
          cart { itemCount } errors { code } } }"""
        body, _ = self.gql(update, {'i': str(item.pk)})
        self.assertEqual(body['data']['updateCartItem']['errors'][0]['code'], 'NOT_FOUND')
        body, _ = self.gql(update, {'i': str(item.pk)}, **{'X-Cart-Token': cart['cartToken']})
        self.assertEqual(body['data']['updateCartItem']['cart']['itemCount'], 3)

    def test_signing_in_with_the_token_gives_the_cart_to_the_shopper(self):
        cart, _ = self._add()
        token = cart['cartToken']
        self.gql('mutation { customerRequestCode(email: "ana@example.com") { ok } }')
        code = re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)
        body, _ = self.gql(
            'mutation($c: String!) { customerVerifyCode(email: "ana@example.com", code: $c) '
            '{ customerToken } }',
            {'c': code},
            **{'X-Cart-Token': token},
        )
        customer_token = body['data']['customerVerifyCode']['customerToken']
        body, _ = self.gql(CART, **{'X-Customer-Token': customer_token})
        self.assertEqual(body['data']['cart']['itemCount'], 1)
        # The anonymous token no longer opens what is now the shopper's cart.
        body, _ = self.gql(
            CART_BY_ID, {'id': body['data']['cart']['id']}, **{'X-Cart-Token': token}
        )
        self.assertIsNone((body.get('data') or {}).get('cart'))
