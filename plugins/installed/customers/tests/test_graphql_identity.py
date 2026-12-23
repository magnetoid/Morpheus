"""A headless shop signs a shopper in over GraphQL and reads their account (R12, v0.234.0).

The code is the storefront's own (one rule in ``core/auth/services.py``), the answer is a
customer token sent back as ``X-Customer-Token``, and every request works from another
origin with no cookie and no CSRF token.
"""

from __future__ import annotations

import json
import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase

from core.hooks import MorpheusEvents, hook_registry
from plugins.installed.customers.models import Address

REQUEST = 'mutation($e: String!) { customerRequestCode(email: $e) { ok errors { code message } } }'
VERIFY = """mutation($e: String!, $c: String!) {
  customerVerifyCode(email: $e, code: $c) {
    customerToken customer { email } errors { code message } } }"""
ME = '{ me { email firstName } }'


class _GraphQLClient(TestCase):
    def setUp(self):
        cache.clear()
        # A headless client: no cookies, and CSRF enforced as a browser would meet it.
        self.client = Client(enforce_csrf_checks=True)

    def gql(self, query, variables=None, **headers):
        response = self.client.post(
            '/graphql/',
            data=json.dumps({'query': query, 'variables': variables or {}}),
            content_type='application/json',
            **{f'HTTP_{k.upper().replace("-", "_")}': v for k, v in headers.items()},
        )
        self.assertEqual(response.status_code, 200, response.content[:300])
        body = response.json()
        self.assertNotIn('errors', body, body)
        return body['data'], response

    def _code(self):
        return re.search(r'\b(\d{6})\b', mail.outbox[-1].body).group(1)

    def _sign_in(self, email='ana@example.com'):
        self.gql(REQUEST, {'e': email})
        data, _ = self.gql(VERIFY, {'e': email, 'c': self._code()})
        return data['customerVerifyCode']['customerToken']


class GraphQLIdentityTests(_GraphQLClient):
    def test_a_code_signs_a_shopper_in_and_the_token_reads_me(self):
        token = self._sign_in()
        self.assertTrue(token)
        data, response = self.gql(ME, **{'X-Customer-Token': token})
        self.assertEqual(data['me']['email'], 'ana@example.com')
        self.assertIn('no-store', response['Cache-Control'])

    def test_without_a_token_me_is_nobody(self):
        data, _ = self.gql(ME)
        self.assertIsNone(data['me'])

    def test_every_address_gets_the_same_answer(self):
        get_user_model().objects.create_user(
            username='known@example.com', email='known@example.com'
        )
        known, _ = self.gql(REQUEST, {'e': 'known@example.com'})
        unknown, _ = self.gql(REQUEST, {'e': 'nobody@example.com'})
        self.assertEqual(known, unknown)

    def test_a_wrong_code_is_refused_and_five_lock_the_address(self):
        self.gql(REQUEST, {'e': 'ana@example.com'})
        right = self._code()
        for _ in range(5):
            data, _ = self.gql(VERIFY, {'e': 'ana@example.com', 'c': '000000'})
            self.assertIsNone(data['customerVerifyCode']['customerToken'])
        data, _ = self.gql(VERIFY, {'e': 'ana@example.com', 'c': right})
        self.assertIsNone(data['customerVerifyCode']['customerToken'])
        self.assertEqual(data['customerVerifyCode']['errors'][0]['code'], 'LOCKED')

    def test_staff_sign_in_on_the_dashboard_only(self):
        get_user_model().objects.create_user(
            username='staff@example.com', email='staff@example.com', is_staff=True
        )
        self.gql(REQUEST, {'e': 'staff@example.com'})
        data, _ = self.gql(VERIFY, {'e': 'staff@example.com', 'c': self._code()})
        self.assertIsNone(data['customerVerifyCode']['customerToken'])
        self.assertEqual(data['customerVerifyCode']['errors'][0]['code'], 'NOT_FOR_STAFF')

    def test_a_second_factor_stops_the_sign_in(self):
        def ask_more(value, **kwargs):
            return object()

        hook_registry.register(MorpheusEvents.AUTH_SECOND_FACTOR, ask_more, priority=1)
        self.addCleanup(hook_registry.unregister, MorpheusEvents.AUTH_SECOND_FACTOR, ask_more)
        self.gql(REQUEST, {'e': 'ana@example.com'})
        data, _ = self.gql(VERIFY, {'e': 'ana@example.com', 'c': self._code()})
        self.assertIsNone(data['customerVerifyCode']['customerToken'])
        self.assertEqual(data['customerVerifyCode']['errors'][0]['code'], 'SECOND_FACTOR_REQUIRED')

    def test_signing_out_ends_the_token(self):
        token = self._sign_in()
        data, _ = self.gql('mutation { customerSignOut { ok } }', **{'X-Customer-Token': token})
        self.assertTrue(data['customerSignOut']['ok'])
        data, _ = self.gql(ME, **{'X-Customer-Token': token})
        self.assertIsNone(data['me'])

    def test_a_sign_in_is_logged_like_the_storefronts(self):
        from core.audit.models import AuditEvent
        from core.auth.sign_ins import SIGN_IN_EVENT

        self._sign_in()
        self.assertTrue(AuditEvent.objects.filter(event_type=SIGN_IN_EVENT).exists())


class GraphQLAddressTests(_GraphQLClient):
    SAVE = """mutation($id: ID, $input: CustomerAddressInput!) {
      saveAddress(id: $id, input: $input) { address { id city isDefault } errors { code message } } }"""
    INPUT = {
        'firstName': 'Ana', 'lastName': 'Kovač', 'addressLine1': '1 Main St',
        'city': 'Zagreb', 'postalCode': '10000', 'country': 'hr', 'isDefault': True,
    }  # fmt: skip

    def test_a_shopper_keeps_their_own_addresses(self):
        token = self._sign_in()
        auth = {'X-Customer-Token': token}
        data, _ = self.gql(self.SAVE, {'input': self.INPUT}, **auth)
        saved = data['saveAddress']['address']
        self.assertEqual(saved['city'], 'Zagreb')
        self.assertEqual(Address.objects.get(pk=saved['id']).country, 'HR')
        data, _ = self.gql(
            self.SAVE, {'id': saved['id'], 'input': {**self.INPUT, 'city': 'Split'}}, **auth
        )
        self.assertEqual(data['saveAddress']['address']['city'], 'Split')
        data, _ = self.gql('{ myAddresses { id city } }', **auth)
        self.assertEqual([a['city'] for a in data['myAddresses']], ['Split'])
        data, _ = self.gql(
            'mutation($id: ID!) { deleteAddress(id: $id) { ok } }', {'id': saved['id']}, **auth
        )
        self.assertTrue(data['deleteAddress']['ok'])
        self.assertFalse(Address.objects.exists())

    def test_a_missing_field_is_refused(self):
        token = self._sign_in()
        data, _ = self.gql(
            self.SAVE, {'input': {**self.INPUT, 'city': ' '}}, **{'X-Customer-Token': token}
        )
        self.assertIsNone(data['saveAddress']['address'])
        self.assertEqual(data['saveAddress']['errors'][0]['code'], 'INVALID')

    def test_another_shoppers_address_is_not_found(self):
        other = get_user_model().objects.create_user(
            username='bo@example.com', email='bo@example.com'
        )
        theirs = Address.objects.create(
            customer=other, first_name='Bo', last_name='B', address_line1='x', city='Oslo',
            state='', postal_code='1', country='NO',
        )  # fmt: skip
        auth = {'X-Customer-Token': self._sign_in()}
        data, _ = self.gql(self.SAVE, {'id': str(theirs.pk), 'input': self.INPUT}, **auth)
        self.assertEqual(data['saveAddress']['errors'][0]['code'], 'NOT_FOUND')
        data, _ = self.gql(
            'mutation($id: ID!) { deleteAddress(id: $id) { ok } }', {'id': str(theirs.pk)}, **auth
        )
        self.assertFalse(data['deleteAddress']['ok'])
        theirs.refresh_from_db()
        self.assertEqual(theirs.city, 'Oslo')

    def test_addresses_need_a_signed_in_shopper(self):
        data, _ = self.gql(self.SAVE, {'input': self.INPUT})
        self.assertEqual(data['saveAddress']['errors'][0]['code'], 'SIGN_IN_REQUIRED')
        data, _ = self.gql('{ myAddresses { id } }')
        self.assertEqual(data['myAddresses'], [])


class GraphQLMyOrdersTests(_GraphQLClient):
    def test_my_orders_lists_only_the_shoppers_own(self):
        from djmoney.money import Money

        from plugins.installed.orders.models import Order

        token = self._sign_in()
        me = get_user_model().objects.get(email='ana@example.com')
        other = get_user_model().objects.create_user(
            username='bo@example.com', email='bo@example.com'
        )
        for i, who in enumerate((me, other)):
            Order.objects.create(
                order_number=f'MO-{i}', customer=who, email=who.email,
                subtotal=Money(10, 'USD'), total=Money(10, 'USD'),
            )  # fmt: skip
        data, _ = self.gql('{ myOrders { orderNumber } }', **{'X-Customer-Token': token})
        self.assertEqual([o['orderNumber'] for o in data['myOrders']], ['MO-0'])
        data, _ = self.gql('{ myOrders { orderNumber } }')
        self.assertEqual(data['myOrders'], [])
