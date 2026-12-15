"""A core API key does what its scopes say on /graphql/ and /v1/orders/ (v0.219.0)."""

from __future__ import annotations

from types import SimpleNamespace

from django.test import Client, RequestFactory, TestCase
from djmoney.money import Money

from api.graphql_permissions import has_scope
from core.models import APIKey


def _order(number):
    from plugins.installed.orders.models import Order

    return Order.objects.create(
        order_number=number, email='a@x.test', subtotal=Money(5, 'EUR'), total=Money(5, 'EUR')
    )


class ApiKeyTests(TestCase):
    def _client_get(self, raw):
        return Client().get('/v1/orders/', HTTP_AUTHORIZATION=f'Bearer {raw}')

    def test_a_key_with_read_orders_lists_orders(self):
        _order('K-1')
        key = APIKey.objects.create(name='k', scopes=['read:orders'])
        response = self._client_get(key._raw_key)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['count'], 1)

    def test_a_key_without_it_is_refused(self):
        key = APIKey.objects.create(name='k', scopes=['catalog.read'])
        self.assertIn(self._client_get(key._raw_key).status_code, (401, 403))

    def test_nobody_is_refused(self):
        self.assertIn(Client().get('/v1/orders/').status_code, (401, 403))

    def _request(self, raw):
        from api.graphql_view import attach_api_key

        request = RequestFactory().post('/graphql/', HTTP_AUTHORIZATION=f'Bearer {raw}')
        request._morph_token_scopes_graphql = set()  # what apply_bearer_user leaves
        attach_api_key(request)
        return SimpleNamespace(context=SimpleNamespace(request=request))

    def test_graphql_reads_the_keys_own_scopes(self):
        key = APIKey.objects.create(name='k', scopes=['catalog.read'])
        info = self._request(key._raw_key)
        self.assertTrue(has_scope(info, 'catalog.read'))
        self.assertFalse(has_scope(info, 'catalog.write'))

    def test_a_switched_off_or_unknown_key_gets_nothing(self):
        key = APIKey.objects.create(name='k', scopes=['admin'], is_active=False)
        self.assertFalse(has_scope(self._request(key._raw_key), 'catalog.read'))
        self.assertFalse(has_scope(self._request('nope'), 'catalog.read'))
