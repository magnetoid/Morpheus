"""Resolving a request's market is one read, whoever the visitor is (v0.243.1)."""

# ruff: noqa: PLC0415
from __future__ import annotations

from unittest import mock

from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext


class ResolveMarketQueriesTests(TestCase):
    def setUp(self):
        from plugins.installed.markets.models import Market

        self.us = Market.objects.create(
            code='us',
            label='US',
            currency='USD',
            country_codes=['US'],
            is_active=True,
            is_default=True,
        )
        self.de = Market.objects.create(
            code='de', label='DE', currency='USD', country_codes=['DE'], is_active=True
        )

    def _resolve(self, country):
        from plugins.installed.markets import services

        with (
            mock.patch.object(services, '_country_from_request', return_value=country),
            CaptureQueriesContext(connection) as ctx,
        ):
            market = services.resolve_market(RequestFactory().get('/'))
        return market, len(ctx.captured_queries)

    def test_a_country_no_market_lists_gets_the_default_in_one_read(self):
        self.assertEqual(self._resolve('JP'), (self.us, 1))

    def test_a_listed_country_gets_its_market(self):
        self.assertEqual(self._resolve('DE'), (self.de, 1))

    def test_no_country_gets_the_default(self):
        self.assertEqual(self._resolve(''), (self.us, 1))

    def test_no_default_and_no_match_is_none(self):
        self.us.is_default = False
        self.us.save()
        self.assertEqual(self._resolve('JP'), (None, 1))
