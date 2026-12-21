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
