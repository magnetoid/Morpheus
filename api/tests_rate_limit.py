"""The API's own limiter (v0.238.6): one visitor is one bucket whatever headers
they send, a made-up token buys no extra allowance, and a cache that is down
never turns an API call into an error."""

from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from api.rate_limit import RateLimitMiddleware


class ApiRateLimitTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.middleware = RateLimitMiddleware(lambda request: HttpResponse('ok'))

    def _post(self, **meta):
        meta.setdefault('HTTP_CF_CONNECTING_IP', '203.0.113.7')
        return self.middleware(RequestFactory().post('/graphql/', **meta))

    def test_a_forwarded_header_does_not_make_a_new_visitor(self):
        with mock.patch.object(RateLimitMiddleware, 'ANON_LIMIT', 3):
            codes = [
                self._post(HTTP_X_FORWARDED_FOR=f'198.51.100.{n}').status_code for n in range(5)
            ]
        self.assertEqual(codes, [200, 200, 200, 429, 429])

    def test_made_up_tokens_share_their_address_allowance(self):
        with mock.patch.object(RateLimitMiddleware, 'TOKEN_LIMIT', 3):
            codes = [
                self._post(HTTP_AUTHORIZATION=f'Bearer made-up-{n:04d}').status_code
                for n in range(5)
            ]
        self.assertEqual(codes, [200, 200, 200, 429, 429])

    def test_one_token_is_one_bucket_from_any_address(self):
        with mock.patch.object(RateLimitMiddleware, 'TOKEN_LIMIT', 2):
            codes = [
                self._post(
                    HTTP_AUTHORIZATION='Bearer the-same-token',
                    HTTP_CF_CONNECTING_IP=f'203.0.113.{n}',
                ).status_code
                for n in range(4)
            ]
        self.assertEqual(codes, [200, 200, 429, 429])

    def test_a_cache_that_answers_nothing_lets_the_call_through(self):
        # django-redis with IGNORE_EXCEPTIONS answers None while Redis is down.
        with mock.patch('api.rate_limit.cache') as broken:
            broken.incr.return_value = None
            self.assertEqual(self._post().status_code, 200)

    def test_a_cache_that_raises_lets_the_call_through(self):
        with mock.patch('api.rate_limit.cache') as broken:
            broken.incr.side_effect = ConnectionError('redis is down')
            self.assertEqual(self._post().status_code, 200)

    def test_other_paths_are_not_counted(self):
        with mock.patch.object(RateLimitMiddleware, 'ANON_LIMIT', 1):
            for _ in range(3):
                response = self.middleware(RequestFactory().get('/products/'))
                self.assertEqual(response.status_code, 200)
