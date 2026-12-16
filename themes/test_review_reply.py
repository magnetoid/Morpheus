"""Every theme's product page shows the shop's reply under a review.

A reply was saved and shown nowhere until v0.224.0. The page also keeps its reviews
in the cache for ten minutes, so the key must change with the reviews and the language.
"""

from __future__ import annotations

from pathlib import Path

from django.test import SimpleTestCase

THEMES = sorted(
    (Path(__file__).parent / 'library').glob('*/templates/storefront/product_detail.html')
)


class ReviewReplyInEveryThemeTests(SimpleTestCase):
    def test_every_theme_shows_replies_and_keys_its_cache_by_the_reviews(self):
        self.assertGreaterEqual(len(THEMES), 6)
        for path in THEMES:
            with self.subTest(theme=path.parts[-4]):
                text = path.read_text()
                self.assertTrue('{% include "storefront/_review_reply.html" %}' in text, 'no reply')
                tag = next(x for x in text.splitlines() if 'cache 600 pdp_reviews' in x)
                self.assertIn('reviews_stamp', tag)
                self.assertIn('request.LANGUAGE_CODE', tag)
