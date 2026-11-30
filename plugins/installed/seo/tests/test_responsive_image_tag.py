"""The responsive-image tag emits only URLs that resolve.

It used to add ``data-src-rel="products/x.jpg"`` — a bare storage path nothing
in the tree read. Crawlers resolved it against the page URL and logged roughly
13,000 404s a month on one store (``/products/<slug>/products/webp/<img>``).
"""

from __future__ import annotations

import re

from django.template import Context, Template
from django.test import SimpleTestCase


def render(src: str) -> str:
    return Template('{% load seo %}{% seo_responsive_image src alt="Cover" %}').render(
        Context({'src': src})
    )


class ResponsiveImageTagTests(SimpleTestCase):
    def test_every_emitted_path_is_absolute(self):
        html = render('/media/products/webp/cover.webp')
        self.assertIn('src="/img/webp/1200/products/webp/cover.webp"', html)
        self.assertIn('/img/avif/400/products/webp/cover.webp 400w', html)
        # No attribute value may start with a bare storage path.
        self.assertNotIn('data-src-rel', html)
        self.assertEqual(re.findall(r'="products/', html), [])

    def test_a_full_address_on_the_stores_own_host_is_one_of_its_files(self):
        # Supernatural stores its journal covers as https://<store>/media/…, and
        # the list served each original (v0.203.2). Another site's picture, or one
        # with a query, is left as it is.
        with self.settings(SITE_BASE_URL='https://shop.example'):
            for src in (
                'https://shop.example/media/journal/cover.png',
                'https://www.shop.example/media/journal/cover.png',
            ):
                with self.subTest(src=src):
                    html = render(src)
                    self.assertIn('/img/avif/400/journal/cover.png 400w', html)
                    self.assertNotIn('shop.example', html)
            for src in (
                'https://elsewhere.example/media/journal/cover.png',
                'https://shop.example/static/cover.png',
                'https://shop.example/media/journal/cover.png?v=2',
            ):
                with self.subTest(src=src):
                    html = render(src)
                    self.assertNotIn('/img/', html)
                    self.assertIn(f'src="{src.replace("&", "&amp;")}"', html)

    def test_with_the_app_off_the_picture_keeps_its_own_address(self):
        # The /img/ route is the app's, mounted only while it is on (v0.203.1).
        from unittest import mock

        from plugins.registry import app_registry

        with mock.patch.object(app_registry, 'is_active', side_effect=lambda name: name != 'seo'):
            html = Template(
                '{% load seo %}{% seo_responsive_image src alt="Cover" priority=True style="width: 100%" %}'
            ).render(Context({'src': '/media/products/cover.jpg'}))
        self.assertNotIn('/img/', html)
        self.assertIn('src="/media/products/cover.jpg"', html)
        self.assertIn('alt="Cover"', html)
        self.assertIn('fetchpriority="high"', html)
        self.assertIn('style="width: 100%"', html)
