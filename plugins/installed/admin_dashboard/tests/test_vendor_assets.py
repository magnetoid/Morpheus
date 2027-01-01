"""The shell's fonts, icons and htmx come from this store, cut to what it uses (v0.256.0).

Every new visit fetched 326 KB of icons (177 of 3,058 used), a 352 KB font and htmx from two
other companies' servers, and every page loaded a 241 KB text editor four of them have.
"""

from __future__ import annotations

import re
from pathlib import Path

from django.conf import settings
from django.template.loader import get_template
from django.test import SimpleTestCase

from plugins.installed.admin_dashboard.templatetags.morph_dashboard import option_label
from plugins.installed.admin_dashboard.tests._shell import shell_source

ROOT = Path(settings.BASE_DIR)
STATIC = ROOT / 'plugins' / 'installed' / 'admin_dashboard' / 'static' / 'admin_dashboard'
BASE = Path(get_template('admin_dashboard/base.html').origin.name)
_ICON = re.compile(r'\bri-[a-z0-9]+(?:-[a-z0-9]+)*\b')
_EXTENDS = '{% extends "admin_dashboard/base.html" %}'


def dashboard_pages():
    for path in (ROOT / 'plugins' / 'installed').rglob('*.html'):
        if 'node_modules' not in path.parts:
            text = path.read_text(encoding='utf-8')
            if _EXTENDS in text:
                yield path.relative_to(ROOT), text


class VendorAssetTests(SimpleTestCase):
    def test_every_icon_named_in_the_tree_is_in_the_font(self):
        have = set(
            re.findall(r'\.(ri-[a-z0-9-]+):before', (STATIC / 'vendor/fonts.css').read_text())
        )
        used: dict[str, str] = {}
        for folder in ('plugins', 'core', 'themes'):
            for path in (ROOT / folder).rglob('*'):
                if path.suffix in {'.html', '.js'} and 'node_modules' not in path.parts:
                    for name in _ICON.findall(path.read_text(encoding='utf-8', errors='ignore')):
                        used.setdefault(name, str(path.relative_to(ROOT)))
        missing = {name: where for name, where in used.items() if name not in have}
        self.assertEqual(missing, {}, 'run frontend/build_fonts.py and commit what it writes')

    def test_the_shell_asks_no_other_server_for_its_files(self):
        loads = re.findall(r'<(?:script|link)[^>]+(?:src|href)="(https?:[^"]+)"', BASE.read_text())
        self.assertEqual(loads, [])

    def test_the_fonts_the_sheet_names_are_there(self):
        css = (STATIC / 'vendor/fonts.css').read_text()
        for name in re.findall(r'url\("([^"]+)"\)', css):
            self.assertTrue((STATIC / 'vendor' / name).is_file(), name)

    def test_the_editor_is_fetched_only_for_a_page_with_a_field_for_it(self):
        base = BASE.read_text()
        self.assertNotIn('<script src="{% static \'richtext/lexical-editor.bundle.js\' %}"', base)
        self.assertIn('data-bundle="{% static \'richtext/lexical-editor.bundle.js\' %}"', base)
        loader = (ROOT / 'plugins/installed/richtext/static/richtext/loader.js').read_text()
        self.assertIn("document.querySelector('[data-richtext]')", loader)


class OneLookTests(SimpleTestCase):
    """The frame reached every page, but the heads and filters inside them were each app's own."""

    def test_a_head_with_actions_uses_the_shared_one(self):
        own = [
            str(path)
            for path, text in dashboard_pages()
            if re.search(
                r'<div class="[^"{%]*\bjustify-between\b[^"]*">\s*(?:<div(?: class="min-w-0")?>\s*)?<h1',
                text,
            )
            and 'class="page-head' not in text
        ]
        self.assertEqual(own, [], 'write <div class="page-head"> around the title and its actions')

    def test_a_title_has_one_size(self):
        odd = {
            str(path): h1
            for path, text in dashboard_pages()
            for h1 in re.findall(r'<h1[^>]*>', text)
            if re.search(r'text-(?:lg|2xl|3xl)', h1)
        }
        self.assertEqual(odd, {})

    def test_applying_a_filter_is_never_the_pages_main_action(self):
        black = [
            str(path)
            for path, text in dashboard_pages()
            for form in re.findall(r'<form method="get".*?</form>', text, re.S)
            if 'btn-primary' in form
        ]
        self.assertEqual(black, [])

    def test_labels_are_in_sentence_case(self):
        shouting = {
            str(path): cls
            for path, text in dashboard_pages()
            for cls in re.findall(r'class="([^"]*)"', text)
            if 'uppercase' in cls.split()
        }
        self.assertEqual(shouting, {}, 'use class="field-label" for a field')

    def test_a_choice_reads_as_words_and_a_name_stays_a_name(self):
        self.assertEqual(option_label('each_parcel'), 'Each parcel')
        self.assertEqual(option_label('refund'), 'Refund')
        for name in ('gpt-4o-mini', 'na', 'USD', 'qwen3-tts-flash', 'eleven_multilingual_v2'):
            self.assertEqual(option_label(name), name)

    def test_a_list_of_several_rows_is_not_cut_to_one(self):
        self.assertIn('select.input:is([multiple], [size]) { height: auto; }', shell_source())
