"""Links to pages that are not there, and the store's own fetches (v0.203.0).

The site audit already followed every internal link to see whether it
redirects; a link to an address that answers 404 was followed too and said
nothing. It is now a finding, whether the link itself or the redirect it leads
through ends nowhere.

The audit and the canonical check fetch the store's pages in process. Those
fetches are the store's, not a visitor's: they must not fill the 404 log the
merchant reads for redirects to add, nor count as redirect hits.
"""

from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase

from core.ratelimit import INTERNAL_REQUEST_ENVIRON_KEY
from plugins.installed.seo.models import NotFoundLog, Redirect
from plugins.installed.seo.services import site_audit
from plugins.installed.seo.tests.test_site_audit_claims import (
    _AuditCase,
    _codes,
    _finding,
    _page,
)


class BrokenLinkTests(_AuditCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Redirect.objects.create(from_path='/old-gone/', to_path='/nothing-here/')

    def test_a_link_to_a_missing_page_or_through_a_redirect_to_one_is_reported(self):
        page = _page(
            body=(
                '<a href="/no-such-page/">gone</a> <a href="/old-gone/">old</a> '
                '<a href="/products/claim-probe/">fine</a>'
            )
        )
        report = self.audit({'/from/': page, '/products/claim-probe/': None})
        broken = _finding(report, 'broken_link')
        self.assertIsNotNone(broken, _codes(report))
        self.assertEqual(broken['severity'], site_audit.CRITICAL)
        self.assertEqual(
            broken['examples'],
            [
                '/from/ links to /no-such-page/ (not found)',
                '/from/ links to /old-gone/ → /nothing-here/ (not found)',
            ],
        )
        self.assertEqual(broken['fix_url'], '/dashboard/seo/redirects/')
        # The redirect is still a detour of its own.
        self.assertIsNotNone(_finding(report, 'link_to_redirect'), _codes(report))

    def test_working_links_and_markup_in_scripts_or_comments_are_quiet(self):
        page = _page(
            body=(
                '<a href="/products/claim-probe/">fine</a> <a href="/cart/">cart</a> '
                '<a href="https://elsewhere.example/no-such-page/">elsewhere</a>'
                '<!-- <a href="/commented-out/">old</a> -->'
                "<script>list.innerHTML = '<a href=\"' + escapeHTML(href) + '\">';</script>"
            )
        )
        report = self.audit({'/from/': page, '/products/claim-probe/': None})
        self.assertIsNone(_finding(report, 'broken_link'), report['findings'])

    def test_the_audits_fetches_leave_no_trace_in_the_404_log(self):
        page = _page(body='<a href="/no-such-page/">gone</a> <a href="/old-gone/">old</a>')
        self.audit({'/from/': page})
        self.assertFalse(NotFoundLog.objects.filter(path='/no-such-page/').exists())
        self.assertFalse(NotFoundLog.objects.filter(path='/nothing-here/').exists())
        self.assertEqual(Redirect.objects.get(from_path='/old-gone/').hit_count, 0)


class InternalRequestTests(TestCase):
    def setUp(self):
        cache.clear()
        Redirect.objects.create(from_path='/was-here/', to_path='/cart/')

    def test_a_visitors_404_and_redirect_still_count(self):
        self.assertEqual(self.client.get('/no-such-page/').status_code, 404)
        self.assertTrue(NotFoundLog.objects.filter(path='/no-such-page/').exists())
        self.assertEqual(self.client.get('/was-here/').status_code, 301)
        self.assertEqual(Redirect.objects.get(from_path='/was-here/').hit_count, 1)

    def test_the_stores_own_request_counts_neither(self):
        internal = {INTERNAL_REQUEST_ENVIRON_KEY: True}
        self.assertEqual(self.client.get('/no-such-page/', **internal).status_code, 404)
        self.assertFalse(NotFoundLog.objects.filter(path='/no-such-page/').exists())
        self.assertEqual(self.client.get('/was-here/', **internal).status_code, 301)
        self.assertEqual(Redirect.objects.get(from_path='/was-here/').hit_count, 0)
