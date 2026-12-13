"""Where things are filed (owner's ask, 2026-12-13: a logical structure).

General, Storefront and Sales channels had become catch-alls, and pages staff work in
every day sat in Settings. Each row here is a place that was wrong once.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase

from plugins.installed.admin_dashboard import navigation
from plugins.registry import app_registry

#: The settings page each app's form belongs to.
PANELS = {
    'catalog': 'products',
    'book_product': 'products',
    'audiobooks': 'products',
    'digital_products': 'products',
    'product_safety': 'products',
    'reviews': 'products',
    'seo': 'seo-analytics',
    'analytics': 'seo-analytics',
    'cloudflare': 'team',
}

#: Pages staff work in: a section's tab, never a settings card.
TABS = {
    '/dashboard/tracking/': ('analytics', ''),
    '/dashboard/inventory/warehouses/': ('products', 'Inventory'),
    '/dashboard/apps/localization/translations/': ('content', ''),
}


class StructureTests(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_superuser(
                username='owner', email='owner@example.com', password='x'
            )
        )

    def test_each_apps_settings_are_on_the_page_that_names_them(self):
        for app, category in PANELS.items():
            with self.subTest(app=app):
                panel = app_registry.settings_panel(app)
                self.assertEqual(navigation.settings_category_key(panel.category), category)
                page = self.client.get(f'/dashboard/settings/{category}/').content.decode()
                self.assertIn(f'/dashboard/settings/{app}/', page)

    def test_working_pages_are_tabs_not_settings_cards(self):
        tabs = {t.url: (t.section, t.group) for t in navigation.tabs() if t.nav == 'main'}
        tools = {t.url for t in navigation.tools()}
        for url, place in TABS.items():
            with self.subTest(url=url):
                self.assertEqual(tabs.get(url), place)
                self.assertNotIn(url, tools)

    def test_a_page_below_a_moved_one_moves_with_it(self):
        tabs, tools = navigation.tabs(), navigation.tools()
        for path in ('/dashboard/tracking/settings/', '/dashboard/tracking/events/'):
            here = navigation.locate(path, tabs, tools)
            self.assertEqual((here.mode, here.section), ('main', 'analytics'), path)

    def test_the_menu_and_settings_call_sales_channels_the_same(self):
        from plugins.installed.admin_dashboard.settings_categories import get_category

        self.assertEqual(navigation.section('channels').label, get_category('channels').label)
