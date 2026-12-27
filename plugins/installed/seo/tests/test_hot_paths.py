"""Reads a storefront request used to repeat in the seo app (v0.243.1)."""

# ruff: noqa: PLC0415
from __future__ import annotations

from unittest import mock

from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from core.errors.context import current_request


class SiteSettingsOncePerRequestTests(TestCase):
    def setUp(self):
        token = current_request.set(RequestFactory().get('/'))
        self.addCleanup(current_request.reset, token)

    def _reads(self, ctx):
        return [q for q in ctx.captured_queries if 'seo_siteseosettings' in q['sql'].lower()]

    def test_the_row_is_read_once(self):
        from plugins.installed.seo.services._helpers import site_settings

        with CaptureQueriesContext(connection) as ctx:
            first, second = site_settings(), site_settings()
        self.assertIs(first, second)
        self.assertEqual(len(self._reads(ctx)), 1)

    def test_a_save_in_the_request_is_seen(self):
        from plugins.installed.seo.models import SiteSeoSettings
        from plugins.installed.seo.services._helpers import site_settings

        site_settings()
        row = SiteSeoSettings.objects.order_by('pk').first() or SiteSeoSettings()
        row.organization_name = 'Changed Org'
        row.save()
        self.assertEqual(site_settings().organization_name, 'Changed Org')

    def test_outside_a_request_every_call_reads(self):
        from plugins.installed.seo.services._helpers import site_settings

        current_request.set(None)
        with CaptureQueriesContext(connection) as ctx:
            site_settings(), site_settings()
        self.assertEqual(len(self._reads(ctx)), 2)


class RedirectRulesOncePerRequestTests(TestCase):
    def test_a_prefixed_path_fetches_the_rules_once(self):
        from plugins.installed.seo.middleware import SeoRedirectMiddleware
        from plugins.installed.seo.services import redirects

        mw = SeoRedirectMiddleware(lambda r: None)
        with mock.patch.object(redirects, '_rules', wraps=redirects._rules) as rules:
            self.assertIsNone(
                mw._redirect_for(RequestFactory().get('/sr/nothing/'), '/sr/nothing/')
            )
        self.assertEqual(rules.call_count, 1)

    def test_a_rule_stored_with_its_prefix_still_fires(self):
        from plugins.installed.seo.middleware import SeoRedirectMiddleware
        from plugins.installed.seo.models import Redirect

        Redirect.objects.create(from_path='/sr/staro/', to_path='/novo/', status_code=301)
        mw = SeoRedirectMiddleware(lambda r: None)
        response = mw._redirect_for(RequestFactory().get('/sr/staro/'), '/sr/staro/')
        self.assertEqual(response.status_code, 301)
