"""The breadcrumb follows the page's NAV location, not the URL path.

Regression for the old path-split trail that rendered
`/dashboard/apps/marketplace/vendors/` as "Dashboard › Apps › Marketplace ›
Vendors" — leaking the internal `apps` discovery-router prefix and ignoring
where the page sits in the navigation. The trail reads
"Dashboard › <Section> › [<Group>] › <Tab>" from admin_dashboard/navigation.py,
without repeating a section's own landing tab or a label equal to the one
before it.
"""

from __future__ import annotations

import re
from html import unescape
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

from plugins.installed.admin_dashboard import navigation
from plugins.installed.admin_dashboard.context_processors import page_trail
from plugins.installed.admin_dashboard.settings_categories import get_category


class _Req:
    def __init__(self, path):
        self.path = path


def _labels(path):
    return [c['label'] for c in page_trail(_Req(path))]


class NavBreadcrumbTests(TestCase):
    def test_apps_prefix_never_leaks(self):
        for path in (
            '/dashboard/apps/marketplace/vendors/',
            '/dashboard/apps/b2b/pricelists/',
            '/dashboard/apps/crm/leads/',
        ):
            self.assertNotIn('Apps', _labels(path), path)

    def test_trail_follows_nav_section(self):
        # marketplace pages are the Vendors tab of Products; its first page IS
        # "Vendors", so the trail does not say it twice.
        self.assertEqual(
            _labels('/dashboard/apps/marketplace/vendors/'), ['Dashboard', 'Products', 'Vendors']
        )
        self.assertEqual(
            _labels('/dashboard/apps/marketplace/payouts/'),
            ['Dashboard', 'Products', 'Vendors', 'Payouts'],
        )

    def test_detail_route_resolves_to_nav_location(self):
        # A register_urls detail route (different URL tree) still resolves to
        # the owning page's place in the navigation, linking back to it.
        trail = page_trail(
            _Req('/dashboard/marketplace/vendors/3f0c9d2e-0000-4000-8000-000000000001/')
        )
        self.assertEqual([c['label'] for c in trail], ['Dashboard', 'Products', 'Vendors'])
        # 'Vendors' is a link back to the list (it is not the leaf here).
        self.assertEqual(trail[-1]['url'], '/dashboard/apps/marketplace/vendors/')

    def test_a_label_is_not_repeated(self):
        # The affiliates list is the first page of Marketing's Affiliates tab:
        # "Affiliates", not "Affiliates › Affiliates".
        self.assertEqual(
            _labels('/dashboard/apps/affiliates/list/'), ['Dashboard', 'Marketing', 'Affiliates']
        )
        self.assertEqual(
            _labels('/dashboard/apps/affiliates/programs/'),
            ['Dashboard', 'Marketing', 'Affiliates', 'Programs'],
        )
        # A tab group still reads section › group › page.
        self.assertEqual(
            _labels('/dashboard/apps/google_shopping/ads/'),
            ['Dashboard', 'Marketing', 'Sales channels', 'Google Ads'],
        )
        # CRM is its own section (2026-10-14): section › page.
        self.assertEqual(
            _labels('/dashboard/apps/crm/pipeline/'), ['Dashboard', 'Customers', 'CRM', 'Pipeline']
        )

    def test_settings_tool_reads_as_settings(self):
        self.assertEqual(
            _labels('/dashboard/apps/webhooks_ui/endpoints/'),
            ['Dashboard', 'Settings', 'Developer', 'Webhooks'],
        )

    def test_core_page_uses_clean_path_fallback(self):
        # Non-registered core pages fall back to the path trail (no 'apps').
        self.assertEqual(_labels('/dashboard/products/'), ['Dashboard', 'Products'])

    def test_home_has_no_breadcrumb(self):
        user = get_user_model().objects.create_superuser(
            username='owner', email='owner@example.com', password='x'
        )
        self.client.force_login(user)
        self.assertNotContains(self.client.get('/dashboard/'), 'aria-label="Breadcrumb"')


class OneSourceTests(TestCase):
    """The menu says where a page is; a view's own trail adds only what is below it.

    About seventy views wrote the whole trail by hand, and the shell preferred it: the
    menu said Settings › Shipping & tax while the page said "Dashboard › Shipping".
    """

    def _labels(self, path, *written):
        return [c['label'] for c in page_trail(_Req(path), list(written))]

    def test_a_handwritten_place_gives_way_to_the_menus(self):
        dash = {'label': 'Dashboard', 'url': '/dashboard/'}
        self.assertEqual(
            self._labels(
                '/dashboard/shipping/zones/',
                dash,
                {'label': 'Shipping', 'url': '/dashboard/shipping/zones/'},
                {'label': 'Shipping'},
            ),
            ['Dashboard', 'Settings', 'Shipping & tax', 'Shipping zones'],
        )
        pricelists = '/dashboard/apps/b2b/pricelists/'
        self.assertEqual(
            self._labels(
                '/dashboard/apps/b2b/pricelists/7/',
                dash,
                {'label': 'B2B', 'url': pricelists},
                {'label': 'Price lists', 'url': pricelists},
                {'label': 'Gold'},
            ),
            ['Dashboard', 'Products', 'Price lists', 'Gold'],
        )

    def test_a_record_and_its_parent_stay(self):
        trail = page_trail(
            _Req('/dashboard/orders/A-1/refund/'),
            [{'label': '#A-1', 'url': '/dashboard/orders/A-1/'}, {'label': 'Refund'}],
        )
        self.assertEqual([c['label'] for c in trail], ['Dashboard', 'Orders', '#A-1', 'Refund'])
        self.assertEqual(trail[1]['url'], '/dashboard/orders/')
        self.assertNotIn('url', trail[-1])

    def test_an_apps_settings_form_is_under_its_category(self):
        self.assertEqual(
            self._labels(
                '/dashboard/settings/seo/',
                {'label': 'Dashboard', 'url': '/dashboard/'},
                {'label': 'Settings', 'url': '/dashboard/settings/'},
                {'label': 'SEO settings'},
            ),
            ['Dashboard', 'Settings', 'SEO & analytics', 'SEO settings'],
        )
        self.assertEqual(
            self._labels(
                '/dashboard/settings/products/',
                {'label': 'Settings', 'url': '/dashboard/settings/'},
                {'label': 'Products'},
            ),
            ['Dashboard', 'Settings', 'Products'],
        )

    def test_a_page_the_menu_does_not_know_keeps_its_own(self):
        self.assertEqual(
            self._labels('/dashboard/nowhere/1/', {'label': 'Dashboard'}, {'label': 'Somewhere'}),
            ['Dashboard', 'Somewhere'],
        )

    def test_no_template_writes_the_trail_by_hand(self):
        root = Path(settings.BASE_DIR) / 'plugins' / 'installed'
        written = [
            str(f.relative_to(root))
            for f in root.glob('*/templates/**/*.html')
            if 'aria-label="Breadcrumb"' in (text := f.read_text()) and 'href="/dashboard/"' in text
        ]
        self.assertEqual(written, [])


class RenderedTrailTests(TestCase):
    def test_every_menu_page_starts_its_trail_where_the_menu_has_it(self):
        user = get_user_model().objects.create_superuser(
            username='owner', email='owner@example.com', password='x'
        )
        self.client.force_login(user)
        for tool in navigation.tools():
            with self.subTest(tool=tool.label):
                body = self.client.get(tool.url).content.decode()
                trail = re.search(r'aria-label="Breadcrumb".*?</nav>', body, re.S)
                self.assertIsNotNone(trail)
                labels = re.findall(r'<(?:a|span)[^>]*>([^<]+)</(?:a|span)>', trail.group(0))
                category = get_category(tool.category).label
                self.assertEqual(
                    [unescape(x) for x in labels[:4]],
                    ['Dashboard', 'Settings', category, tool.label],
                )
