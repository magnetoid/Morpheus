"""Every theme shows the store's own logo, symbol and browser icon (v0.202.0).

A store's marks were theme files: the travel themes typed a monogram and a
wordmark, Irving's menu and footer drew a square whatever was uploaded, each
theme linked a tab icon of its own and the PWA block added the bookshop's
beside it. The merchant now uploads the images under Settings → General
(``core/brand.py``) and every theme reads them; with none set a theme looks as
it did.

Rendered under every theme that can run in this process, because a theme that
skips one of these is invisible in every other theme's tests.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

import pathlib
import re

from django.core.cache import cache
from django.test import TestCase

from core.tests.test_brand import SVG, ico, png, store
from themes.test_head_contract import _activate_theme, _contract_themes

_ICON = re.compile(r'<link[^>]+rel="icon"[^>]*>')
_TOUCH = re.compile(r'<link[^>]+rel="apple-touch-icon"[^>]*>')
#: Themes whose design has a small mark beside the store's name.
_HAVE_A_MARK = ('montenegro', 'croatia', 'irving_survival', 'dawnchild', 'hyper')
#: Themes that ship a tab icon of their own.
_OWN_ICON = ('montenegro', 'croatia')


class BrandImagesEveryThemeTests(TestCase):
    def _home(self) -> str:
        cache.clear()
        response = self.client.get('/', HTTP_USER_AGENT='Mozilla/5.0 (brand test)')
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def _each_theme(self):
        names = _contract_themes()
        self.assertIn('dot_books', names)
        for name in names:
            with self.subTest(theme=name):
                _activate_theme(self, name)
                yield name

    def test_with_nothing_uploaded_a_theme_looks_as_it_did(self):
        for name in self._each_theme():
            html = self._home()
            icons = _ICON.findall(html)
            self.assertEqual(len(icons), 1, icons)
            expected = f'{name}/favicon.ico' if name in _OWN_ICON else 'href="/favicon.ico"'
            self.assertIn(expected, icons[0])
            self.assertNotIn('data-brand=', html)
            self.assertLessEqual(len(_TOUCH.findall(html)), 1)

    def test_the_symbol_is_the_tab_icon_the_home_screen_icon_and_the_themes_mark(self):
        row = store(symbol=('mark.png', png()))
        for name in self._each_theme():
            html = self._home()
            icons, touch = _ICON.findall(html), _TOUCH.findall(html)
            self.assertEqual(len(icons), 1, icons)
            self.assertIn(f'href="{row.symbol.url}"', icons[0])
            self.assertIn('type="image/png"', icons[0])
            self.assertEqual(len(touch), 1, touch)
            self.assertIn(row.symbol.url, touch[0])
            if name in _HAVE_A_MARK:
                self.assertIn('data-brand="symbol"', html)
                self.assertIn(f'<img src="{row.symbol.url}"', html)

    def test_an_icon_of_its_own_takes_the_tab_from_the_symbol(self):
        row = store(symbol=('mark.svg', SVG), favicon=('tab.ico', ico()))
        for _name in self._each_theme():
            html = self._home()
            icons = _ICON.findall(html)
            self.assertEqual(len(icons), 1, icons)
            self.assertIn(f'href="{row.favicon.url}"', icons[0])
            self.assertIn('type="image/x-icon"', icons[0])

    def test_the_logo_stands_where_the_theme_showed_the_name(self):
        row = store(logo=('logo.png', png((300, 80))))
        for name in self._each_theme():
            html = self._home()
            self.assertIn(f'<img src="{row.logo.url}"', html)
            if name in ('montenegro', 'croatia'):
                # The header, the menu drawer and the footer.
                self.assertEqual(html.count('data-brand="logo"'), 3)
                # It says its size, so the page does not move when it loads.
                self.assertIn('width="300" height="80"', html)
                # The typed wordmark and monogram are gone from the header and the menu.
                self.assertNotIn('<span class="text-primary">experience</span>', html)
            if name == 'irving_survival':
                # The top bar, the menu drawer and the footer: the last two drew
                # the square mark whatever was uploaded.
                self.assertEqual(html.count('data-brand="logo"'), 3)
                self.assertNotIn('class="wordmark__mark"', html)

    def test_the_sign_in_page_of_a_travel_theme_shows_the_brand_too(self):
        row = store(logo=('logo.png', png((300, 80))))
        shown = 0
        for name in self._each_theme():
            if name not in ('montenegro', 'croatia'):
                continue
            cache.clear()
            html = self.client.get('/auth/login/', HTTP_USER_AGENT='Mozilla/5.0').content.decode()
            self.assertIn(f'<img src="{row.logo.url}"', html)
            shown += 1
        if not shown:
            self.skipTest('no travel theme can run without its app')


class NoThemeLinksItsOwnIconTests(TestCase):
    """Two ``rel="icon"`` links compete, and the browser's pick is not the
    merchant's. A page's head gets its icon from ``{% brand_icons %}`` alone."""

    def test_no_storefront_template_writes_an_icon_link(self):
        repo = pathlib.Path(__file__).resolve().parents[1]
        roots = [repo / 'themes' / 'library', repo / 'plugins' / 'installed']
        comments = re.compile(r'{%\s*comment\s*%}.*?{%\s*endcomment\s*%}|{#.*?#}', re.S)
        offenders = []
        for root in roots:
            for template in root.rglob('templates/**/*.html'):
                relative = template.relative_to(repo).as_posix()
                # The dashboard is the platform's own page, not the store's.
                if '/admin_dashboard/' in relative:
                    continue
                markup = comments.sub('', template.read_text(errors='ignore'))
                if re.search(r'rel=["\'](?:shortcut )?icon["\']', markup):
                    offenders.append(relative)
        self.assertEqual(offenders, [])

    def test_every_theme_calls_the_tag_once(self):
        repo = pathlib.Path(__file__).resolve().parents[1]
        for base in sorted((repo / 'themes' / 'library').glob('*/templates/storefront/base.html')):
            with self.subTest(theme=base.parts[-4]):
                self.assertEqual(base.read_text().count('{% brand_icons'), 1)
