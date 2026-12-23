"""A headless shopper's token decides who the request is for, before any shared state.

`X-Customer-Token` and `X-Cart-Token` are read by the GraphQL view, after the
response cache and the idempotency middleware have run. Both of those must tell
token requests apart themselves: the cache would serve one buyer's price to
another, and a retried `addToCart` would add its quantity twice.
"""

from __future__ import annotations

import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, override_settings

from api.idempotency import IdempotencyMiddleware
from api.middleware import GraphQLCacheMiddleware
from core.auth import customer_tokens
from plugins.installed.orders import cart_tokens


class _Session:
    def __init__(self, key=''):
        self.session_key = key


class _Cart:
    def __init__(self, pk):
        self.pk = pk


def _customer(email='buyer@example.com'):
    return get_user_model().objects.create_user(username=email, email=email, password=None)


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class CatalogCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.calls = 0

        def downstream(request):
            self.calls += 1
            return JsonResponse({'data': {'call': self.calls}})

        self.mw = GraphQLCacheMiddleware(downstream)

    def _post(self, **meta):
        request = RequestFactory().post(
            '/graphql/',
            json.dumps({'query': 'query { products { id name } }'}),
            content_type='application/json',
            **meta,
        )
        request.user = AnonymousUser()
        return self.mw(request)

    def test_a_customer_token_request_neither_reads_nor_fills_the_cache(self):
        self._post()  # an anonymous visitor fills the cache
        self._post(HTTP_X_CUSTOMER_TOKEN=customer_tokens.issue(_customer()))
        self.assertEqual(self.calls, 2)
        self._post(HTTP_X_CUSTOMER_TOKEN=customer_tokens.issue(_customer('b@example.com')))
        self.assertEqual(self.calls, 3)

    def test_a_cart_token_request_is_not_cached(self):
        self._post(HTTP_X_CART_TOKEN=cart_tokens.issue(_Cart('c1')))
        self._post(HTTP_X_CART_TOKEN=cart_tokens.issue(_Cart('c1')))
        self.assertEqual(self.calls, 2)


class IdempotencyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.calls = 0

    def _view(self, request):
        self.calls += 1
        return JsonResponse({'data': {'n': self.calls}})

    def _post(self, session='', **meta):
        request = RequestFactory().post(
            '/graphql/',
            '{"query":"mutation{ping}"}',
            content_type='application/json',
            HTTP_IDEMPOTENCY_KEY='k1',
            **meta,
        )
        request.session = _Session(session)
        request.user = AnonymousUser()
        return IdempotencyMiddleware(self._view)(request)

    def test_a_retry_with_a_customer_token_runs_once(self):
        token = customer_tokens.issue(_customer())
        self._post(HTTP_X_CUSTOMER_TOKEN=token)
        second = self._post(HTTP_X_CUSTOMER_TOKEN=token)
        self.assertEqual(self.calls, 1)
        self.assertEqual(second['Idempotency-Replayed'], 'true')

    def test_a_retry_with_a_cart_token_runs_once(self):
        token = cart_tokens.issue(_Cart('c1'))
        self._post(HTTP_X_CART_TOKEN=token)
        self.assertEqual(self._post(HTTP_X_CART_TOKEN=token)['Idempotency-Replayed'], 'true')
        self.assertEqual(self.calls, 1)

    def test_the_token_names_the_caller_not_the_guest_cookie(self):
        # Two shoppers behind one leftover guest cookie never read each other's answer.
        self._post(session='shared', HTTP_X_CUSTOMER_TOKEN=customer_tokens.issue(_customer()))
        self._post(
            session='shared',
            HTTP_X_CUSTOMER_TOKEN=customer_tokens.issue(_customer('b@example.com')),
        )
        self.assertEqual(self.calls, 2)

    def test_a_revoked_or_forged_token_is_not_remembered(self):
        user = _customer()
        token = customer_tokens.issue(user)
        self._post(HTTP_X_CUSTOMER_TOKEN=token)
        customer_tokens.revoke(user)
        self.assertIsNone(self._post(HTTP_X_CUSTOMER_TOKEN=token).get('Idempotency-Replayed'))
        self._post(HTTP_X_CART_TOKEN='forged')
        self._post(HTTP_X_CART_TOKEN='forged')
        self.assertEqual(self.calls, 4)
