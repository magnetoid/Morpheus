"""A page opened from the menu, or put back by the Back button, is wired up (v0.204.2).

A boosted click swaps #main-content outerHTML, and htmx hands its swap events the
old element, which has left the page. Every initialiser searched it, so a page
opened from the menu had no rich text editor, no bulk-action bar, no
unsaved-changes bar and no AJAX save until it was reloaded. The Back button puts
back a copy of the page's markup without its listeners, so a run-once mark kept in
an attribute left those parts dead there too. Checked in a browser; these tests
pin the shapes it depends on.
"""

from __future__ import annotations

import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

_STATIC = Path(settings.BASE_DIR) / 'plugins/installed/admin_dashboard/static/admin_dashboard'
_JS = _STATIC / 'dashboard.js'
_UPLOADER = _STATIC / 'media-uploader.js'
_BASE = (
    Path(settings.BASE_DIR)
    / 'plugins/installed/admin_dashboard/templates/admin_dashboard/base.html'
)


class ProductEditorMarkTests(SimpleTestCase):
    def test_going_from_one_product_to_another_wires_the_second(self):
        """While it swaps, htmx gives an element the attributes of the old one with the
        same id: Duplicate opened the copy with a picker that thought itself mounted."""
        apps = Path(settings.BASE_DIR) / 'plugins/installed'
        for path in (
            _STATIC / 'category-picker.js',
            apps / 'metafields/templates/metafields/_inline_editor.html',
            apps / 'seo/templates/seo/_meta_panel.html',
            apps / 'audiobooks/templates/audiobooks/blocks/product_form_card.html',
        ):
            src = path.read_text(encoding='utf-8')
            marks = re.findall(r'(dataset\.\w*(?:Init|Wired|Bound)\b|data-[\w-]*ready)', src)
            self.assertEqual(marks, [], path.name)


class CategoryPickerTests(SimpleTestCase):
    def test_the_second_product_of_a_visit_gets_its_pickers(self):
        """htmx runs the page's script again after a swap; the script used to see that it
        was loaded and leave, so the second product had no category fields."""
        src = (_STATIC / 'category-picker.js').read_text(encoding='utf-8')
        self.assertNotIn('if (window.Morph.CategoryPicker) return;', src)
        self.assertIn('return window.Morph.CategoryPicker.init();', src)


class SwappedPageTests(SimpleTestCase):
    def test_reinit_works_on_the_content_in_the_page(self):
        js = _JS.read_text(encoding='utf-8')
        self.assertIn('Morph.liveRoot = function', js)
        reinit = js[js.index('Morph.reinit = function') :]
        reinit = reinit[: reinit.index('\n  };\n')]
        self.assertIn('var scope = Morph.liveRoot(root);', reinit)
        # The bulk bar on a list reached by a click: the old code bound only
        # [data-morph-bulk], which no template has.
        self.assertIn('Morph.bulk.init(scope)', reinit)
        # The unsaved-changes bar is part of the page the Back button replaces.
        self.assertIn('attachSaveBarHandlers();', reinit)
        self.assertIn('self._bar.isConnected', js)

    def test_the_swap_handler_hands_the_live_content_to_the_editor(self):
        base = _BASE.read_text(encoding='utf-8')
        handler = base[base.index("addEventListener('htmx:afterSwap'") :]
        handler = handler[: handler.index('syncSidebarMode')]
        self.assertIn('window.Morph.liveRoot(e.detail.target)', handler)
        self.assertIn('MorphRichText.scan(root)', handler)
        self.assertNotIn('scan(e.detail.target)', handler)
        # The editor's own scan mounts a restored copy again; the shell knows
        # nothing of how (richtext/tests/test_bundle_current.py).
        self.assertNotIn('__lexicalEditor', handler)
        self.assertNotIn('data-rte-mount', handler)

    def test_no_initialiser_marks_itself_with_an_attribute(self):
        # htmx keeps each page's markup for the Back button: an attribute mark
        # comes back with it, without the listeners it stood for.
        for path in (_JS, _UPLOADER):
            src = path.read_text(encoding='utf-8')
            marks = re.findall(r'dataset\.(_?morph\w*|_media\w*)\s*=', src)
            # morphConfirmed is set just before a plain form.submit(), which
            # leaves the page: htmx keeps no copy of that page.
            marks = [m for m in marks if m != 'morphConfirmed']
            self.assertEqual(marks, [], path.name)
        js = _JS.read_text(encoding='utf-8')
        self.assertIn('bar._morphBulk = true;', js)
        self.assertIn('form._morphDirty = true;', js)
        self.assertIn('form._morphAjaxBound = true;', js)
        self.assertIn('bar._morphSaveBar = true;', js)
        self.assertIn('root._mediaUploaderBound = true;', _UPLOADER.read_text(encoding='utf-8'))
