"""The installed app and the home screen show the store's symbol (v0.202.0).

The manifest listed this app's own icons, the bookshop's, for every store, and
the block it adds to each page wrote a second ``rel="icon"`` beside the theme's:
a travel store's tab could show the bookshop's circle.
"""

from __future__ import annotations

import json

from django.template.loader import render_to_string
from django.test import TestCase

from core.tests.test_brand import SVG, png, store


class ManifestIconTests(TestCase):
    def _icons(self) -> list[dict]:
        return json.loads(self.client.get('/manifest.webmanifest').content)['icons']

    def test_a_store_without_a_symbol_keeps_the_shipped_icons(self):
        sizes = [icon['sizes'] for icon in self._icons()]
        self.assertIn('192x192', sizes)
        self.assertIn('512x512', sizes)

    def test_the_symbol_is_the_apps_icon_at_its_real_size(self):
        row = store(symbol=('mark.png', png((512, 512))))
        self.assertEqual(
            self._icons(),
            [{'src': row.symbol.url, 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'}],
        )

    def test_an_svg_symbol_fits_any_size(self):
        row = store(symbol=('mark.svg', SVG))
        self.assertEqual(
            self._icons(),
            [{'src': row.symbol.url, 'sizes': 'any', 'type': 'image/svg+xml', 'purpose': 'any'}],
        )


class RegisterBlockTests(TestCase):
    def _block(self, **context) -> str:
        return render_to_string('pwa/blocks/register.html', {'csp_nonce': 'n', **context})

    def test_it_writes_no_tab_icon_of_its_own(self):
        self.assertNotIn('rel="icon"', self._block())

    def test_its_home_screen_icon_steps_aside_for_the_stores_symbol(self):
        self.assertIn('rel="apple-touch-icon"', self._block())
        self.assertNotIn(
            'rel="apple-touch-icon"', self._block(STORE_TOUCH_ICON_URL='/media/store/mark.png')
        )
