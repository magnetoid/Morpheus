"""`Idempotency-Key` on /graphql/ and /v1/ (v0.219.0).

The middleware existed and sat in no list. It also filed every caller without a
session user under one name, so two agents (or two guests) that sent the same key
would have read each other's answer.
"""

from __future__ import annotations

import json
from unittest import mock

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.test import RequestFactory, SimpleTestCase, TestCase

from api.idempotency import IdempotencyMiddleware


class _Session:
    def __init__(self, key):
        self.session_key = key


class IdempotencyTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.calls = 0
        self.standing = {'a': 'scopes-a', 'b': 'scopes-b'}
        self.answer = lambda: JsonResponse({'data': {'n': self.calls}})

    def _view(self, request):
        self.calls += 1
        return self.answer()

    def _post(
        self,
        key='k1',
        *,
        body='{"query":"mutation{ping}"}',
        bearer='a',
        path='/graphql/',
        session='',
    ):
        extra = {'HTTP_IDEMPOTENCY_KEY': key} if key else {}
        if bearer:
            extra['HTTP_AUTHORIZATION'] = f'Bearer {bearer}'
        request = RequestFactory().post(path, body, content_type='application/json', **extra)
        request.session = _Session(session)
        with mock.patch('api.idempotency._bearer_standing', side_effect=self.standing.get):
            return IdempotencyMiddleware(self._view)(request)

    def test_a_retry_gets_the_first_answer_and_runs_once(self):
        first, second = self._post(), self._post()
        self.assertEqual(self.calls, 1)
        self.assertEqual(first.content, second.content)
        self.assertEqual(second['Idempotency-Replayed'], 'true')
        self.assertIn('no-store', second['Cache-Control'])

    def test_no_key_changes_nothing(self):
        self._post(key='')
        self._post(key='')
        self.assertEqual(self.calls, 2)

    def test_another_caller_never_reads_the_answer(self):
        self._post(bearer='a')
        self._post(bearer='b')
        self._post(bearer='', session='s1')
        self._post(bearer='', session='s2')
        self.assertEqual(self.calls, 4)

    def test_a_caller_nobody_can_tell_apart_is_not_remembered(self):
        self._post(bearer='')
        self._post(bearer='')
        self.assertEqual(self.calls, 2)

    def test_the_same_key_with_another_request_is_refused(self):
        self._post()
        response = self._post(body='{"query":"mutation{other}"}')
        self.assertEqual(response.status_code, 422)
        self.assertEqual(self.calls, 1)

    def test_a_request_still_running_is_not_started_twice(self):
        inner = []

        def view(request):
            self.calls += 1
            if self.calls == 1:
                inner.append(self._post())
            return JsonResponse({'data': 1})

        with mock.patch.object(self, '_view', view):
            self._post()
        self.assertEqual(self.calls, 1)
        self.assertEqual(inner[0].status_code, 409)

    def test_a_failure_can_be_retried(self):
        for answer in (
            lambda: HttpResponse('x', status=500),
            lambda: HttpResponse('x', status=429),
            lambda: JsonResponse({'data': None, 'errors': [{'message': 'x'}]}),
            lambda: JsonResponse({'data': {'completeOrder': {'errors': [{'message': 'x'}]}}}),
            lambda: JsonResponse({'data': {'updateProduct': {'error': 'x'}}}),
            lambda: JsonResponse({'data': {'createPaymentIntent': {'success': False}}}),
            lambda: JsonResponse({'data': {'setTranslation': {'ok': False}}}),
        ):
            cache.clear()
            self.calls = 0
            self.answer = answer
            self._post()
            self._post()
            self.assertEqual(self.calls, 2)

    def test_a_read_is_never_remembered(self):
        for query in ('{orders{id}}', 'query Q{orders{id}}', 'not graphql'):
            self.calls = 0
            self._post(key=query, body=json.dumps({'query': query}))
            self._post(key=query, body=json.dumps({'query': query}))
            self.assertEqual(self.calls, 2, query)

    def test_a_token_whose_access_changed_reads_nothing_back(self):
        self._post()
        self.standing['a'] = 'fewer-scopes'
        response = self._post()
        self.assertEqual(response.status_code, 403)
        self.assertNotIn(b'"n"', response.content)
        self.assertEqual(self.calls, 1)

    def test_a_revoked_token_reads_nothing_back(self):
        self._post()
        self.standing['a'] = None
        self.answer = lambda: HttpResponse('refused by the view', status=401)
        self.assertEqual(self._post().status_code, 401)

    def test_a_crash_frees_the_key(self):
        def boom():
            raise RuntimeError('boom')

        self.answer = boom
        with self.assertRaises(RuntimeError):
            self._post()
        self.answer = lambda: JsonResponse({'data': 1})
        self.assertEqual(self._post().status_code, 200)

    def test_other_paths_are_left_alone(self):
        self._post(path='/cart/add/')
        self._post(path='/cart/add/')
        self.assertEqual(self.calls, 2)

    def test_a_cache_that_is_down_never_blocks_a_request(self):
        with mock.patch('api.idempotency.cache') as broken:
            broken.get.return_value = None
            broken.add.return_value = False
            self.assertEqual(self._post().status_code, 200)

    def test_an_overlong_key_is_refused(self):
        self.assertEqual(self._post(key='k' * 256).status_code, 400)

    def test_it_is_switched_on_behind_the_rate_limiters(self):
        order = settings.MIDDLEWARE
        self.assertGreater(
            order.index('api.idempotency.IdempotencyMiddleware'),
            order.index('core.ratelimit.RateLimitMiddleware'),
        )


class IdempotencyEndToEndTests(TestCase):
    def test_a_bearer_client_without_cookies(self):
        from django.test import Client

        from core.models import APIKey

        cache.clear()
        key = APIKey.objects.create(name='k', scopes=[])
        client = Client(enforce_csrf_checks=True)

        def post():
            return client.post(
                '/graphql/',
                json.dumps({'query': 'mutation { ping }'}),
                content_type='application/json',
                HTTP_AUTHORIZATION=f'Bearer {key._raw_key}',
                HTTP_IDEMPOTENCY_KEY='e2e-1',
            )

        self.assertEqual(post().json(), {'data': {'ping': 'pong'}})
        self.assertEqual(post()['Idempotency-Replayed'], 'true')

    def test_a_revoked_or_narrowed_key_cannot_read_its_old_answer(self):
        from django.test import Client

        from core.models import APIKey

        for change in ({'is_active': False}, {'scopes': []}):
            cache.clear()
            key = APIKey.objects.create(name='k', scopes=['orders.write'])

            def post(key=key):
                return Client().post(
                    '/graphql/',
                    json.dumps({'query': 'mutation { ping }'}),
                    content_type='application/json',
                    HTTP_AUTHORIZATION=f'Bearer {key._raw_key}',
                    HTTP_IDEMPOTENCY_KEY='revoked-1',
                )

            post()
            self.assertEqual(post().get('Idempotency-Replayed'), 'true')
            APIKey.objects.filter(pk=key.pk).update(**change)
            self.assertIsNone(post().get('Idempotency-Replayed'), change)
