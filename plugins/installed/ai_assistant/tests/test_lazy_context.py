"""The AI context is built when read, not on every request (v0.243.1)."""

# ruff: noqa: PLC0415
from __future__ import annotations

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase


class _Unread:
    """A user that fails the test if anything looks at it."""

    def __getattr__(self, name):
        raise AssertionError(f'request.user.{name} was read')


class LazyContextTests(SimpleTestCase):
    def _request(self, user):
        request = RequestFactory().get('/')
        request.user = user
        return request

    def test_a_request_that_never_reads_it_never_loads_the_user(self):
        from plugins.installed.ai_assistant.middleware import AIContextMiddleware

        response = AIContextMiddleware(lambda r: HttpResponse('ok'))(self._request(_Unread()))
        self.assertEqual(response.status_code, 200)

    def test_a_reader_gets_the_signed_in_customer(self):
        from plugins.installed.ai_assistant.middleware import AIContextMiddleware

        class _User:
            id = 7
            is_authenticated = True

        seen = {}

        def view(request):
            ctx = getattr(request, 'ai_context', None)
            seen['customer'], seen['tier'] = ctx.customer_id, ctx.personalization_tier
            return HttpResponse('ok')

        AIContextMiddleware(view)(self._request(_User()))
        self.assertEqual(seen, {'customer': '7', 'tier': 'full'})
