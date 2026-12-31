"""The gallery's arrows, in a real browser, under every goods theme.

Owner, 2026-12-31: the arrows stand outside the picture, without a circle, and the first
click always counts. Neither can be read off the markup: where an arrow ends up is each
theme's CSS together with the app's, and a lost click is timing. So Chromium opens a product
with four pictures, measures, and presses.

Runs only with ``MORPHEUS_BROWSER_TESTS=1`` (CI's ``browser-checkout`` job, which fails on a
skip). ``PLAYWRIGHT_CHANNEL=chrome`` drives an installed Chrome instead of Playwright's own.
"""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from decimal import Decimal

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.core.files.base import ContentFile
from django.test import override_settings
from djmoney.money import Money

from plugins.installed.catalog.models import Product, ProductImage
from themes.registry import theme_registry

ENABLED = os.environ.get('MORPHEUS_BROWSER_TESTS') == '1'
THEMES = ['dot_books', 'supernatural_shop', 'dawnchild', 'hyper', 'irving_survival']
PICTURES = 4

# The picture in view, as a number: 1.5 is half way between the second and the third.
AT = """() => { const t = document.querySelector('[data-slider-track]');
  return Math.round(t.scrollLeft / t.clientWidth * 100) / 100; }"""
BOXES = """() => { const box = (s) => { const r = document.querySelector(s).getBoundingClientRect();
    return { left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width, height: r.height }; };
  return { picture: box('[data-slider-track]'), prev: box('[data-slider-prev]'), next: box('[data-slider-next]'),
    prevMark: box('[data-slider-prev] svg'), nextMark: box('[data-slider-next] svg'),
    circle: getComputedStyle(document.querySelector('[data-slider-next]')).backgroundColor }; }"""


def picture(shade: int) -> ContentFile:
    from PIL import Image

    out = io.BytesIO()
    Image.new('RGB', (600, 800), (shade, 90, 140)).save(out, 'PNG')
    return ContentFile(out.getvalue(), name=f'{shade}.png')


@unittest.skipUnless(ENABLED, 'browser tests run with MORPHEUS_BROWSER_TESTS=1')
class BrowserArrowTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        # Playwright's sync API runs an event loop in this thread; Django refuses ORM calls
        # from such a thread unless told the test owns it.
        os.environ.setdefault('DJANGO_ALLOW_ASYNC_UNSAFE', 'true')
        media = tempfile.TemporaryDirectory()
        cls.addClassCleanup(media.cleanup)
        # Real files: the suite keeps uploads in memory, where /img/ finds nothing to show.
        files = {'BACKEND': 'django.core.files.storage.FileSystemStorage'}
        cls.enterClassContext(
            override_settings(
                MEDIA_ROOT=media.name, STORAGES={**settings.STORAGES, 'default': files}
            )
        )
        super().setUpClass()
        from playwright.sync_api import sync_playwright  # a missing package fails, never skips

        cls._pw = sync_playwright().start()
        cls.addClassCleanup(cls._pw.stop)
        cls.browser = cls._pw.chromium.launch(channel=os.environ.get('PLAYWRIGHT_CHANNEL') or None)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.product = Product.objects.create(
            name='Browser Lamp', slug='browser-lamp', sku='BL-1', status='active',
            price=Money(Decimal('12.00'), 'USD'), requires_shipping=True,
        )  # fmt: skip
        for n in range(PICTURES):
            ProductImage.objects.create(
                product=self.product, image=picture(40 * n), sort_order=n, is_primary=n == 0
            )

    def _open(self, theme):
        override = override_settings(MORPHEUS_ACTIVE_THEME=theme)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(setattr, theme_registry, '_active_name', theme_registry._active_name)
        theme_registry.set_active(theme)
        context = self.browser.new_context(viewport={'width': 1280, 'height': 800})
        self.addCleanup(context.close)
        page = context.new_page()
        page.goto(f'{self.live_server_url}/products/{self.product.slug}/')
        page.wait_for_selector('[data-slider-next]')
        return page

    def _press(self, page, which, pause=900):
        """A press with the mouse where the arrow is now, as a hand does it."""
        box = page.locator(f'[data-slider-{which}]').bounding_box()
        page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
        page.wait_for_timeout(pause)
        return page.evaluate(AT)

    def _beside(self, page, width, height):
        """Both arrows clear of the picture, bare, level with its middle, and on the screen."""
        page.set_viewport_size({'width': width, 'height': height})
        page.wait_for_timeout(400)
        found = page.evaluate(BOXES)
        shown = found['picture']
        self.assertLessEqual(found['prev']['right'], shown['left'] + 0.5)
        self.assertGreaterEqual(found['next']['left'], shown['right'] - 0.5)
        self.assertEqual(found['circle'], 'rgba(0, 0, 0, 0)')
        for mark in ('prevMark', 'nextMark'):
            self.assertGreaterEqual(found[mark]['left'], 0)
            self.assertLessEqual(found[mark]['right'], width)
            middle = (found[mark]['top'] + found[mark]['bottom']) / 2
            self.assertAlmostEqual(middle, (shown['top'] + shown['bottom']) / 2, delta=2)
        # The whole press area is on the screen, or it would widen a phone's page.
        self.assertGreaterEqual(found['prev']['left'], 0)
        self.assertLessEqual(found['next']['right'], width)
        if width < 768:  # the picture keeps most of a phone's width
            self.assertGreater(shown['width'], width * 0.6)

    def test_the_arrows_under_every_theme(self):
        for theme in THEMES:
            page = self._open(theme)
            with self.subTest(theme=theme, what='every press moves'):
                # From the first picture the left arrow goes to the last, and on round.
                self.assertEqual(self._press(page, 'prev'), PICTURES - 1)
                self.assertEqual(self._press(page, 'next'), 0)
                self.assertEqual(self._press(page, 'next'), 1)
                # Two quick presses are two pictures.
                self._press(page, 'next', pause=90)
                self.assertEqual(self._press(page, 'next'), 3)
                chosen = page.locator('[data-slider-thumb][aria-selected="true"]')
                self.assertEqual(chosen.get_attribute('data-slider-thumb'), '3')
            with self.subTest(theme=theme, what='a press while the page is laid out again'):
                self._press(page, 'prev', pause=60)
                page.set_viewport_size({'width': 1000, 'height': 700})
                page.wait_for_timeout(900)
                self.assertEqual(page.evaluate(AT), 2)
            for width, height in ((1440, 900), (1024, 768), (390, 844), (320, 640)):
                with self.subTest(theme=theme, width=width):
                    self._beside(page, width, height)
                    self.assertEqual(page.evaluate(AT) % 1, 0)  # still on one whole picture
