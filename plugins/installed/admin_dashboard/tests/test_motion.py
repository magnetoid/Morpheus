"""Motion and feedback in the dashboard (v0.207.0). Checked in a browser; these pin the
shapes it depends on."""

from __future__ import annotations

import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from plugins.installed.admin_dashboard.tests._shell import shell_source
from plugins.installed.catalog.models import Product

_APP = Path(settings.BASE_DIR) / 'plugins/installed/admin_dashboard'
_BASE = shell_source()
_JS = (_APP / 'static/admin_dashboard/dashboard.js').read_text()
_MOTION = (_APP / 'static/admin_dashboard/motion.css').read_text()


class MotionTests(SimpleTestCase):
    def test_the_progress_bar_shows(self):
        """htmx marks the bar itself (it is the body's hx-indicator), not a parent of it."""
        self.assertIn('hx-indicator="#htmx-progress"', _BASE)
        self.assertIn('#htmx-progress.htmx-request {', _BASE)
        self.assertNotIn('.htmx-request #htmx-progress', _BASE)

    def test_the_sheet_loads_before_tailwind(self):
        self.assertLess(_BASE.index('motion.css'), _BASE.index('tailwind.css'))

    def test_one_list_of_colours(self):
        self.assertIsNone(re.search(r'#[0-9a-f]{3,8}\b(?=\s*[;,)])|rgba?\(', _MOTION))

    def test_reduced_motion_covers_every_movement(self):
        block = re.search(r'prefers-reduced-motion: reduce\) \{\s*\*,[^}]*\}', _BASE).group(0)
        for part in ('animation-duration', 'animation-iteration-count', 'transition-duration'):
            self.assertIn(part, block)


class LeavingTests(SimpleTestCase):
    """What opened with a movement closes with one, and is out of the way at once."""

    def _rule(self, selector: str) -> str:
        return _MOTION.split(f'\n{selector} {{', 1)[1].split('}', 1)[0]

    def test_what_is_leaving_takes_no_click(self):
        for selector in (
            '.dropdown-menu[popover]:not(:popover-open)',
            ':is(#morph-palette, #morph-confirm-modal)[hidden]',
            '#morph-save-bar[hidden]',
            'dialog.morph-modal:not([open])',
        ):
            self.assertIn('pointer-events: none', self._rule(selector), selector)

    def test_a_closing_menu_does_not_play_its_entrance_again(self):
        # Losing data-placed hands it to the shell's own entrance (shell-tokens.css).
        self.assertIn('animation: none', self._rule('.dropdown-menu[popover]:not(:popover-open)'))

    def test_a_closing_form_keeps_its_layout(self):
        # [open] goes first: a column set only there would fold into a row on the way out.
        self.assertRegex(_BASE, r'\.morph-modal--form \{ flex-direction: column; \}')

    def test_a_closing_form_gives_up_its_ids_at_once(self):
        modal = (_APP / 'static/admin_dashboard/modal.js').read_text()
        close = modal[modal.index('  function close() {') : modal.index('  function refresh()')]
        self.assertLess(close.index("removeAttribute('id')"), close.index('setTimeout('))

    def test_a_saved_row_is_not_marked_again_by_the_back_button(self):
        self.assertIn("querySelectorAll('tr.is-saved')", _JS)


class SaveFeedbackTests(SimpleTestCase):
    def test_a_refused_save_stays_unsaved(self):
        self.assertIn(
            "addEventListener('morph:save-failed', () => { snap = before; check(); })", _JS
        )

    def test_a_refused_field_is_shown_as_text(self):
        body = _JS[_JS.index('function _showRefusals') :]
        body = body[: body.index('\n  }\n')]
        self.assertIn('note.textContent', body)
        self.assertNotIn('innerHTML', body)

    def test_a_working_mark_is_not_kept_for_the_back_button(self):
        self.assertIn("'htmx:beforeHistorySave'", _JS)


class SavedMessageTests(TestCase):
    def test_a_save_in_place_says_so_now_and_not_on_the_next_page(self):
        staff = get_user_model().objects.create_superuser(
            username='m', email='m@example.test', password='x'
        )
        self.client.force_login(staff)
        product = Product.objects.create(name='Told', slug='told', sku='T', price=5)
        url = f'/dashboard/products/{product.pk}/'
        data = self.client.post(
            url,
            {'name': 'Told', 'status': 'draft', 'product_type': 'simple', 'price': '5.00'},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        ).json()
        self.assertEqual(data['messages'], [{'text': 'Product saved.', 'level': 'success'}])
        self.assertNotIn('Product saved.', self.client.get(url).content.decode())
