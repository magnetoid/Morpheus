"""The right side of a dashboard page: nothing covers a button (v0.204.3).

Owner, 2026-12-05, after the menus: "check if there is something now on right side
of page to improve". Found in a browser:
- Linda's floating button sat on the Save button of the unsaved-changes bar, on a
  desktop and a phone, so a click in the middle of Save opened Linda.
- On a phone, a page's buttons crushed its heading into a column one word wide
  (the product editor, Sales Channels): fifty apps' title rows could not wrap.
- The page's Help took a line of its own above every page, while the top bar held
  a gear for Settings, which the sidebar and the account menu also link.
- A staff member with no name showed as their email, cut off ("dashadmin@example....").
The browser check is the proof; these tests pin the shapes it depends on.
"""

from __future__ import annotations

import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from plugins.installed.admin_dashboard.templatetags.morph_dashboard import email_name
from plugins.installed.admin_dashboard.tests._shell import shell_source

_ROOT = Path(settings.BASE_DIR)
_APP = _ROOT / 'plugins/installed/admin_dashboard'
_BASE = shell_source()
_JS = (_APP / 'static/admin_dashboard/dashboard.js').read_text()
_WIDGET = (_ROOT / 'core/assistant/templates/assistant/_floating_widget.html').read_text()


class LindaClearsTheSaveBarTests(SimpleTestCase):
    def test_the_button_sits_where_the_page_says(self):
        opening = re.search(r'<div id="morph-assistant" style="([^"]*)"', _WIDGET).group(1)
        self.assertIn('bottom: var(--linda-bottom, 1.25rem)', opening)
        # The open panel keeps inside the window when the button rises.
        self.assertIn('max-height: calc(100vh - 3.75rem - var(--linda-bottom, 1.25rem))', _WIDGET)

    def test_the_button_rises_while_the_bar_shows(self):
        self.assertRegex(_BASE, r'body\.has-save-bar \{ --linda-bottom: 5\.5rem; \}')
        # The class the rule reads is the one the save bar's script sets.
        self.assertIn("document.body.classList.add('has-save-bar')", _JS)
        self.assertIn("document.body.classList.remove('has-save-bar')", _JS)


class TitleRowsWrapTests(SimpleTestCase):
    def test_a_title_row_wraps_on_a_phone(self):
        phone = re.search(
            r'@media \(max-width: 767px\) \{\s*(#main-content [^{]+)\{([^}]*)\}', _BASE
        )
        self.assertIsNotNone(phone)
        self.assertIn('.justify-between:has(> h1, > div > h1)', phone.group(1))
        self.assertIn('flex-wrap: wrap', phone.group(2))


class HelpInTheTopBarTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='right-side',
            email='pat.lee@example.test',
            password='x',
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(self.user)

    def _header(self, body: str) -> str:
        return re.search(r'<header .*?</header>', body, re.S).group(0)

    def test_the_top_bar_links_the_pages_help(self):
        body = self.client.get('/dashboard/products/').content.decode()
        header = self._header(body)
        self.assertRegex(
            header, r'<a id="page-help-link"[^>]* href="/dashboard/help/catalog/"[^>]* aria-label="'
        )
        # #main-content carries it, for the link to follow a boosted swap.
        self.assertIn('data-help-url="/dashboard/help/catalog/"', body)
        self.assertIn('main.dataset.helpUrl', _BASE)

    def test_the_page_carries_no_help_line_and_no_gear(self):
        body = self.client.get('/dashboard/products/').content.decode()
        self.assertNotIn('class="page-help"', body)
        self.assertNotIn('aria-label="Settings"><i data-lucide="settings"', self._header(body))

    def test_a_help_page_hides_the_link(self):
        header = self._header(self.client.get('/dashboard/help/').content.decode())
        self.assertRegex(header, r'<a id="page-help-link"[^>]* hidden>')

    def test_a_person_without_a_name_shows_their_emails_name(self):
        header = self._header(self.client.get('/dashboard/').content.decode())
        chip = re.search(r'<button id="user-menu-toggle".*?</button>', header, re.S).group(0)
        self.assertIn('>pat.lee</span>', chip)
        self.assertNotIn('pat.lee@example.test', chip)


class EmailNameTests(SimpleTestCase):
    def test_it_keeps_the_part_before_the_at(self):
        self.assertEqual(email_name('pat.lee@example.test'), 'pat.lee')

    def test_a_name_passes_through(self):
        self.assertEqual(email_name('Pat Lee'), 'Pat Lee')
        self.assertEqual(email_name(''), '')
        self.assertEqual(email_name(None), '')
