"""Every dashboard menu opens through one controller, and none covers another.

Owner, 2026-12-04: "some of menus are overlaping". Five menus were opened by four
pieces of code (the account menu's own toggle, a binder in base.html, a second in
dashboard.js, the products list's `<details>`), and each toggle stopped the click,
so notifications, the account menu and Columns stayed open on top of one another;
a menu near the bottom ran off the window under Linda's button. `Morph.menus`
(dashboard.js) now opens every `[data-dropdown]` as a popover: one at a time, an
outside click or Escape closes it, it is placed inside the window, and it sits in
the top layer above Linda. On a phone the drawer sat under its own backdrop, so a
tap on a link closed it. The behaviour was checked in a browser; these tests pin
the shapes it depends on.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from djmoney.money import Money

from plugins.installed.admin_dashboard.tests._shell import shell_source
from plugins.installed.catalog.models import Product

_ROOT = Path(settings.BASE_DIR)
_APP = _ROOT / 'plugins/installed/admin_dashboard'
_JS = _APP / 'static/admin_dashboard/dashboard.js'
_BASE = _APP / 'templates/admin_dashboard/base.html'


def _rule(css: str, selector: str) -> str:
    match = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css)
    assert match, f'no rule for {selector}'
    return match.group(1)


class OneMenuControllerTests(SimpleTestCase):
    def test_only_morph_menus_binds_a_dropdown(self):
        js = _JS.read_text(encoding='utf-8')
        self.assertIn('Morph.menus = (function', js)
        self.assertEqual(js.count("querySelectorAll('[data-dropdown]')"), 1)
        base = shell_source()
        self.assertNotIn("querySelectorAll('[data-dropdown]')", base)
        self.assertNotIn("'user-menu-panel').style", base)

    def test_menus_in_swapped_content_are_bound(self):
        # A boosted click swaps #main-content outerHTML and htmx hands reinit the
        # old, detached element: upgrading only that bound none of the new menus.
        js = _JS.read_text(encoding='utf-8')
        reinit = js[js.index('Morph.reinit = function') :]
        self.assertIn('Morph.menus.upgrade(document);', reinit[: reinit.index('\n  };\n')])

    def test_a_menu_restored_by_the_back_button_is_bound_again(self):
        # htmx keeps each page's markup for Back. A bound mark kept in an attribute
        # came back with it, without the listeners, and the restored menus never
        # opened; a property is not in the markup.
        js = _JS.read_text(encoding='utf-8')
        body = js[js.index('function bind(box)') :]
        body = body[: body.index('\n    }\n')]
        self.assertIn('if (box._morphMenu) return;', body)
        self.assertNotIn('dataset.', body)
        self.assertNotIn("setAttribute('data-", body)

    def test_a_closed_menu_stays_hidden_whatever_its_own_display(self):
        # The date range panel carries an inline display: flex, which beats the
        # browser's rule that hides a closed popover.
        css = shell_source()
        self.assertIn(
            'display: none !important', _rule(css, '.dropdown-menu[popover]:not(:popover-open)')
        )

    def test_no_template_floats_a_details_menu(self):
        # A <details> menu never closes on an outside click or Escape and stays
        # open beside every other menu: use data-dropdown.
        floating = []
        for path in sorted(_ROOT.glob('plugins/**/templates/**/*.html')):
            lines = path.read_text(encoding='utf-8', errors='ignore').splitlines()
            for i, line in enumerate(lines):
                if '<details' in line and any(
                    re.search(r'position:\s*absolute|\babsolute\b', nxt) for nxt in lines[i : i + 6]
                ):
                    floating.append(f'{path.relative_to(_ROOT)}:{i + 1}')
        self.assertEqual(floating, [])

    def test_the_phone_drawer_sits_above_its_backdrop(self):
        css = shell_source()
        drawer = re.search(r'z-index:\s*(\d+)', _rule(css, '#sidebar.sidebar'))
        backdrop = re.search(r'z-index:\s*(\d+)', _rule(css, '#sidebar-backdrop'))
        self.assertTrue(drawer and backdrop)
        self.assertGreater(int(drawer.group(1)), int(backdrop.group(1)))


class RenderedMenusTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username='menus', email='menus@example.com', password='x', is_staff=True
        )
        self.client.force_login(user)
        # The Columns menu shows only above a list with products in it.
        Product.objects.create(
            name='Item',
            slug='item',
            sku='SKU-1',
            status='active',
            price=Money(Decimal('9.00'), 'USD'),
        )

    def test_the_account_menu_and_columns_use_the_shared_menu(self):
        body = self.client.get('/dashboard/products/').content.decode()
        account = re.search(r'<div id="user-menu"[^>]*>', body).group(0)
        self.assertIn('data-dropdown', account)
        self.assertRegex(body, r'<button id="user-menu-toggle"[^>]*data-dropdown-toggle')
        self.assertRegex(body, r'<div id="user-menu-panel" class="dropdown-menu" hidden')
        self.assertRegex(body, r'data-dropdown data-column-chooser')

    def test_the_sidebar_brand_row_carries_no_version_chip(self):
        # The version is in the account menu; the chip crowded the brand row.
        body = self.client.get('/dashboard/').content.decode()
        brand = re.search(r'<aside id="sidebar".*?<nav id="nav-main"', body, re.S).group(0)
        self.assertNotIn(settings.MORPHEUS_VERSION, brand)
