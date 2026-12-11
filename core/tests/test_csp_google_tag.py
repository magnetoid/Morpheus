"""The storefront's report-only policy names the hosts of Google's tag.

The tracking app loads gtag.js / GTM and sends hits to Google Analytics
(v0.127.0), and the policy did not list them, so every page view on a store with
a tag filed a violation report about the store's own analytics.
"""

from __future__ import annotations

from django.test import SimpleTestCase

from core.security_headers import _CSP_REPORT_ONLY


def _directive(name: str) -> list[str]:
    for part in _CSP_REPORT_ONLY.split(';'):
        words = part.split()
        if words and words[0] == name:
            return words[1:]
    return []


class GoogleTagPolicyTests(SimpleTestCase):
    def test_the_tag_may_load(self):
        self.assertIn('https://*.googletagmanager.com', _directive('script-src'))

    def test_the_tag_may_send_its_hits(self):
        sources = _directive('connect-src')
        for host in (
            'https://*.google-analytics.com',
            'https://*.analytics.google.com',
            'https://*.googletagmanager.com',
        ):
            self.assertIn(host, sources)
