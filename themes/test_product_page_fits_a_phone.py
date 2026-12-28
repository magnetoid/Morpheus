"""A product page is never wider than the phone it is on.

A bare ``fr`` track never shrinks below its content, and a gallery's strip of nine
thumbnails is 568px of it: Hyper's product pages were 423px wide on a 390px phone, so the
price and "Add to cart" ran off the screen. dot_books and Dawnchild already had
``minmax(0, …)``; this holds every theme to it.
"""

from __future__ import annotations

import re
from pathlib import Path

from django.test import SimpleTestCase

LIBRARY = Path(__file__).resolve().parent / 'library'
PAGES = sorted(LIBRARY.glob('*/templates/storefront/product_detail.html'))


def _tracks(columns: str) -> list[str]:
    """``minmax(0, min(600px, 48%)) 1fr`` as its two tracks."""
    out, depth = [''], 0
    for char in columns.strip():
        depth += (char == '(') - (char == ')')
        if char == ' ' and not depth:
            out.append('')
        else:
            out[-1] += char
    return [track for track in out if track]


class ProductPageFitsAPhoneTests(SimpleTestCase):
    def test_no_column_of_the_product_grid_is_held_open_by_its_content(self):
        checked = 0
        for page in PAGES:
            text = re.sub(r'/\*.*?\*/', '', page.read_text(encoding='utf-8'), flags=re.S)
            rules = re.findall(
                r'\.pdp-grid\s*\{[^}]*?grid-template-columns:\s*([^;!}]+)', text
            ) + re.findall(
                r'style="[^"]*grid-template-columns:\s*([^;"]+)[^"]*"\s+class="pdp-grid"', text
            )
            for columns in rules:
                checked += 1
                for track in _tracks(columns):
                    with self.subTest(theme=page.parts[-4], columns=columns):
                        self.assertTrue(track.startswith('minmax(0,'), track)
        self.assertGreaterEqual(checked, 10, 'the product grids were not found')

    def test_a_long_category_name_does_not_widen_the_product_list(self):
        # A select is as wide as its longest option: "Anti-Infection & Antimicrobial Products"
        # made Supernatural's list 471px wide on a 390px phone.
        page = LIBRARY / 'supernatural_shop/templates/storefront/product_list.html'
        text = page.read_text(encoding='utf-8')
        picks = re.findall(r'<select name="(?:category|sort)"[^>]*style="([^"]*)"', text)
        self.assertEqual(len(picks), 2)
        for style in picks:
            self.assertIn('max-width: 100%', style)
