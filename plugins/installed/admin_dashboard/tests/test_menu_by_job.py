"""The menu is the merchant's jobs (v0.244.0).

Until then the sidebar held twelve sections that folded open to ninety links,
and the same links again as tabs above every page. Now it is seven entries and
Settings; an entry folds open to its section's first row of tabs (v0.247.0), and a
section that used to be an entry of its own (CRM, Vendors, Sales channels, SEO,
Affiliates) is one tab of the section its work belongs to.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

import re

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from plugins.installed.admin_dashboard import navigation

_SIDEBAR = re.compile(r'<nav id="nav-main".*?</nav>', re.S)
JOBS = ['home', 'orders', 'products', 'customers', 'marketing', 'content', 'analytics']


class MenuByJobTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='menu-owner',
            email='menu-owner@example.test',
            password='x',
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(self.user)

    def _nav(self, path):
        request = RequestFactory().get(path)
        request.user = self.user
        return navigation.build(request)

    def test_the_menu_is_the_seven_jobs_and_settings(self):
        sidebar = _SIDEBAR.search(self.client.get('/dashboard/').content.decode()).group(0)
        self.assertEqual(re.findall(r'data-section="([a-z]+)"', sidebar), [*JOBS, 'settings'])

    def test_an_entry_folds_open_to_its_tabs(self):
        """Owner, 2026-12-27: the fold-out menu is back, over the seven jobs."""
        html = self.client.get('/dashboard/orders/').content.decode()
        sidebar = _SIDEBAR.search(html).group(0)
        self.assertIn('class="nav-group has-children is-open" data-group="orders"', sidebar)
        self.assertIn('class="nav-group has-children" data-group="products"', sidebar)
        self.assertIn('class="nav-group" data-group="home"', sidebar)
        self.assertIn('data-tab="/dashboard/orders/" class="nav-sublink active"', sidebar)
        self.assertEqual(sidebar.count('nav-sublink active'), 1)

    def test_a_merged_section_is_one_line_marked_on_all_its_pages(self):
        nav = self._nav('/dashboard/')
        marketing = next(s for s in nav['sections'] if s['key'] == 'marketing')['children']
        labels = [c['label'] for c in marketing]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertIn('SEO', labels)
        self.assertLess(sum(len(s['children']) for s in nav['sections']), 60)
        seo = [t for t in navigation.tabs(self.user) if t.filed == 'seo' and t.nav == 'main']
        inside = self._nav(seo[-1].url)
        line = next(c for c in marketing if c['label'] == 'SEO')
        self.assertEqual(inside['tab_url'], line['url'])

    def test_the_menu_and_the_tabs_are_the_same_list(self):
        for sec in self._nav('/dashboard/')['sections']:
            if not sec['children']:
                continue
            strip = self._nav(sec['url'])['tabs']
            with self.subTest(section=sec['key']):
                self.assertEqual(
                    [(c['label'], c['url']) for c in sec['children']],
                    [(t['label'], t['url']) for t in strip],
                )

    def test_every_page_is_two_clicks_from_its_entry(self):
        # Entry -> a tab (or a group's tab) -> a sub-tab. Never deeper.
        entries = {s['key'] for s in self._nav('/dashboard/')['sections']}
        for tab in navigation.tabs(self.user):
            if tab.nav != 'main' or tab.section == 'ai':
                continue
            with self.subTest(page=tab.url):
                self.assertIn(tab.section, entries)
                nav = self._nav(tab.url)
                on = [t for t in nav['tabs'] if t['active']] + [
                    t for t in nav['subtabs'] if t['active']
                ]
                self.assertIn(tab.url, [t['url'] for t in nav['tabs'] + nav['subtabs']])
                self.assertTrue(on, 'the page marks no tab')

    def test_a_merged_section_keeps_the_name_its_apps_file_under(self):
        filed = {t.filed for t in navigation.tabs(self.user)}
        for name, (section, group, _icon) in navigation.SECTION_MERGES.items():
            with self.subTest(name=name):
                self.assertEqual(navigation.main_section_key(name), section)
                self.assertEqual(navigation.section(name).label, group)
                if name in filed:
                    mine = [t for t in navigation.tabs(self.user) if t.filed == name]
                    self.assertEqual({t.section for t in mine}, {section})
                    self.assertEqual({t.group for t in mine}, {group})

    def test_a_sections_own_pages_come_before_the_merged_ones(self):
        labels = [t['label'] for t in self._nav('/dashboard/marketing/')['tabs']]
        self.assertEqual(labels[0], 'Overview')
        self.assertEqual(labels[-3:], ['Sales channels', 'SEO', 'Affiliates'])

    def test_linda_is_a_door_in_the_top_bar_not_a_menu_entry(self):
        html = self.client.get('/dashboard/').content.decode()
        self.assertNotIn('data-section="ai"', html)
        self.assertRegex(html, r'<a id="linda-link" href="/dashboard/assistant/"')
        nav = self._nav('/dashboard/assistant/')
        self.assertEqual(nav['section'], 'ai')
        self.assertTrue(nav['linda']['active'])
        self.assertTrue(nav['tabs'], "Linda's own pages keep their tabs")

    def test_the_apps_catalogue_still_groups_by_the_filed_name(self):
        from plugins.registry import app_registry

        seo = navigation.describe_app(app_registry.get('seo'))
        self.assertIn('SEO', str(seo))
