"""The template context reuses the market MarketMiddleware resolved (v0.204.2).

Every page resolved the visitor's market twice: once in the middleware and again
in the context processor.
"""

from __future__ import annotations

from django.test import RequestFactory, TestCase

from plugins.installed.markets.models import Market
from plugins.installed.markets.services import market_context


class MarketContextReuseTests(TestCase):
    def test_the_middleware_market_is_used_without_a_query(self):
        request = RequestFactory().get('/')
        request.market = Market(code='eu', label='Europe', currency='EUR', default_locale='de')
        with self.assertNumQueries(0):
            ctx = market_context(request)
        self.assertIs(ctx['active_market'], request.market)
        self.assertEqual(ctx['market_currency'], 'EUR')

    def test_no_market_from_the_middleware_stays_none(self):
        request = RequestFactory().get('/')
        request.market = None
        with self.assertNumQueries(0):
            ctx = market_context(request)
        self.assertIsNone(ctx['active_market'])

    def test_without_the_middleware_it_resolves_itself(self):
        Market.objects.create(
            code='us', label='US', currency='USD', is_active=True, is_default=True
        )
        ctx = market_context(RequestFactory().get('/'))
        self.assertEqual(ctx['active_market'].code, 'us')
