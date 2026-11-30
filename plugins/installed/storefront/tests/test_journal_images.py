"""A journal article's images (v0.203.1).

The owner asked for journal pictures a little wider than the text, opening full
size on a click. One block serves every theme (storefront/blocks/journal_images.html
plus storefront/journal-images.js): its rules select ``article
[itemprop="articleBody"] img``, so every theme's article must keep that shape, and
the block must reach only the article page.
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile

from django.core.cache import cache
from django.test import TestCase

from plugins.installed.cms.models import Page
from themes.test_head_contract import _activate_theme, _contract_themes


class JournalImageTests(TestCase):
    def setUp(self):
        cache.clear()
        Page.objects.create(
            slug='pictures-post',
            title='Pictures post',
            state='published',
            body='<p>Some text.</p><p><img src="/media/journal/view.jpg" alt="A view"></p>',
            metadata={'category': 'journal'},
        )

    def test_every_theme_puts_the_picture_where_the_rules_reach_it(self):
        themes = _contract_themes()
        self.assertGreaterEqual(len(themes), 4, themes)
        for name in themes:
            with self.subTest(theme=name):
                _activate_theme(self, name)
                cache.clear()
                response = self.client.get('/journal/pictures-post/')
                self.assertEqual(response.status_code, 200)
                body = response.content.decode()
                head = body.split('</head>', 1)[0]
                self.assertIn('article [itemprop="articleBody"] img', head)
                script = re.search(r'<script[^>]*journal-images[^>]*>', head)
                self.assertIsNotNone(script, name)
                self.assertIn('nonce=', script.group(0))
                self.assertIn('data-enlarge="Enlarge image"', script.group(0))
                article = body.split('<article', 1)[1].split('</article>', 1)[0]
                self.assertRegex(
                    article,
                    re.compile(
                        r'itemprop="articleBody"[^>]*>.*?<img src="/media/journal/view\.jpg"', re.S
                    ),
                )

    def test_no_other_page_carries_it(self):
        for path in ('/', '/journal/'):
            with self.subTest(path=path):
                self.assertNotIn('journal-images', self.client.get(path).content.decode())

    def test_a_large_picture_is_marked_to_be_wider_whatever_sizes_it(self):
        # Live, the posts' pictures carry a width and often an inline width:100%
        # (dotbooks), and the travel themes set width:100%: the rule must reach a
        # large picture over both, and never stretch a small one (v0.203.2).
        page = Page.objects.create(
            slug='sized-post',
            title='Sized post',
            state='published',
            body='<p>Text.</p>',
            metadata={'category': 'journal'},
        )
        # Written as dotbooks' editorial posts are stored: a save through the
        # model would drop the inline style, which the live posts carry.
        Page.objects.filter(pk=page.pk).update(
            body=(
                '<p>Text.</p>'
                '<p><img src="/media/journal/big.jpg" alt="Big" width="1600" height="900" '
                'style="display:block;width:100%;max-width:100%;height:auto"></p>'
                '<p><img src="/media/journal/small.jpg" alt="Small" width="300" height="200"></p>'
                '<p><img src="/media/journal/unsized.jpg" alt="Unsized"></p>'
            )
        )
        for name in _contract_themes():
            with self.subTest(theme=name):
                _activate_theme(self, name)
                cache.clear()
                body = self.client.get('/journal/sized-post/').content.decode()
                head = body.split('</head>', 1)[0]
                self.assertIn('img[data-journal-wide]{width:calc(100% + 6rem)!important', head)
                # Never past the picture's own width (Codex P2 on #230).
                self.assertIn('var(--journal-w,', head)
                self.assertRegex(body, r'<img data-journal-wide src="/media/journal/big\.jpg"')
                self.assertIn(
                    'style="--journal-w:1600px;display:block;width:100%;max-width:100%;height:auto"',
                    body,
                )
                self.assertRegex(body, r'<img src="/media/journal/small\.jpg"')
                self.assertRegex(body, r'<img src="/media/journal/unsized\.jpg"')

    def test_the_mark_reads_only_the_width_attribute(self):
        from plugins.installed.storefront.views.content import mark_wide_images

        for html, marked in (
            (
                '<IMG SRC="a.jpg" WIDTH=1200>',
                '<img data-journal-wide style="--journal-w:1200px;" SRC="a.jpg" WIDTH=1200>',
            ),
            (
                '<img src="a.jpg" width="800" style=\'margin:0\'>',
                '<img data-journal-wide src="a.jpg" width="800" style=\'--journal-w:800px;margin:0\'>',
            ),
        ):
            with self.subTest(html=html):
                self.assertEqual(mark_wide_images(html), marked)
        for html in (
            '<img src="a.jpg" data-width="1600">',
            '<img src="a.jpg" style="width:1600px">',
            '<img src="a.jpg" width="799">',
            '<img data-journal-wide src="a.jpg" width="900">',
            '<img src="a.jpg" width="1600" style=width:100%>',
        ):
            with self.subTest(html=html):
                self.assertEqual(mark_wide_images(html), html)


class JournalListImageTests(TestCase):
    """The journal list shows each post's picture (owner, 2026-11-30): the one
    `cms.services.journal_dict` finds (a cover in the metadata, else the body's first
    image), linked to the post, and nothing for a post without one."""

    def setUp(self):
        cache.clear()
        Page.objects.create(
            slug='pictures-post',
            title='Pictures post',
            state='published',
            body='<p>Some text.</p><p><img src="/media/journal/view.jpg" alt="A view"></p>',
            metadata={'category': 'journal'},
        )
        Page.objects.create(
            slug='plain-post',
            title='Plain post',
            state='published',
            body='<p>Only words.</p>',
            metadata={'category': 'journal'},
        )

    def _entry(self, body, slug):
        for part in body.split('<article')[1:]:
            entry = part.split('</article>', 1)[0]
            if f'href="/journal/{slug}/"' in entry:
                return entry
        self.fail(f'no entry for {slug}')

    def test_every_theme_shows_the_picture_of_a_post_that_has_one(self):
        for name in _contract_themes():
            with self.subTest(theme=name):
                _activate_theme(self, name)
                cache.clear()
                response = self.client.get('/journal/')
                self.assertEqual(response.status_code, 200)
                body = response.content.decode()
                pictured = self._entry(body, 'pictures-post')
                self.assertIn('journal/view.jpg', pictured)
                self.assertRegex(
                    pictured, r'href="/journal/pictures-post/"[^>]*>\s*(<picture>)?<(source|img)'
                )
                self.assertNotIn('<img', self._entry(body, 'plain-post'))

    def test_with_seo_off_the_list_shows_the_picture_itself(self):
        # The resized copies are the seo app's route; switched off, the list
        # names the picture's own file instead of a copy that is not served.
        from plugins.registry import app_registry

        self.assertTrue(app_registry.is_active('seo'))
        app_registry.deactivate('seo')
        self.addCleanup(cache.clear)
        self.addCleanup(app_registry.activate, 'seo')
        for name in sorted(set(_contract_themes()) - {'dawnchild'}):
            with self.subTest(theme=name):
                _activate_theme(self, name)
                cache.clear()
                response = self.client.get('/journal/')
                self.assertEqual(response.status_code, 200)
                pictured = self._entry(response.content.decode(), 'pictures-post')
                self.assertIn('src="/media/journal/view.jpg"', pictured)
                self.assertNotIn('/img/', pictured)

    def test_the_list_serves_smaller_copies_in_their_own_shape(self):
        # Dawnchild drew its own list before v0.203.1. The others serve resized
        # copies, and keep each picture's shape (Montenegro's are panoramas, which
        # a fixed 16:9 box would blur) up to a height: the file's size is written
        # on the image, so the list does not move as the pictures load.
        from PIL import Image

        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        os.makedirs(os.path.join(media, 'journal'))
        Image.new('RGB', (1800, 440), 'white').save(os.path.join(media, 'journal', 'view.jpg'))
        with self.settings(MEDIA_ROOT=media):
            for name in sorted(set(_contract_themes()) - {'dawnchild'}):
                with self.subTest(theme=name):
                    _activate_theme(self, name)
                    cache.clear()
                    body = self.client.get('/journal/').content.decode()
                    pictured = self._entry(body, 'pictures-post')
                    self.assertIn('/img/avif/800/journal/view.jpg 800w', pictured)
                    self.assertIn('width="1200" height="293"', pictured)
                    self.assertIn('max-height: 25rem', pictured)
                    self.assertIn('alt=""', pictured)
