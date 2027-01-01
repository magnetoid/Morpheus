"""`{% description_sections %}`: a product's long text set out in parts with its photos."""

from __future__ import annotations

from django.test import SimpleTestCase
from django.utils.safestring import SafeString

from plugins.installed.storefront.templatetags.product_text import description_sections

TEXT = (
    '<p>Intro.</p><h2>What it is</h2><p>One.</p><h2>Set-up</h2><p>Two.</p>'
    '<h2>Questions</h2><h3>Loud?</h3><p>No.</p><h3>Heavy?</h3><p>Yes.</p>'
)


def photo(n, **more):
    return {'url': f'/media/{n}.jpg', 'altText': str(n), 'sortOrder': n, **more}


class DescriptionSectionsTests(SimpleTestCase):
    def test_the_photos_after_the_first_stand_beside_the_text_in_order(self):
        found = description_sections(TEXT, [photo(2), photo(0, isPrimary=True), photo(1)])
        self.assertEqual(found['picture']['altText'], '1')
        self.assertEqual(
            [s['title'] for s in found['sections']], ['What it is', 'Set-up', 'Questions']
        )
        pictures = [s['picture'] and s['picture']['altText'] for s in found['sections']]
        self.assertEqual(pictures, ['2', None, None])
        # And together, for a page that lets them take turns.
        self.assertEqual([p['altText'] for p in found['pictures']], ['1', '2'])

    def test_a_list_of_questions_takes_no_photo_and_the_first_one_an_anchor(self):
        found = description_sections(TEXT, [photo(n) for n in range(9)])
        self.assertEqual([bool(s['picture']) for s in found['sections']], [True, True, False])
        self.assertEqual([s['anchor'] for s in found['sections']], ['', '', 'questions'])
        self.assertEqual(
            [q['title'] for q in found['sections'][2]['questions']], ['Loud?', 'Heavy?']
        )

    def test_one_photo_or_none(self):
        for images in ([photo(0)], [], None, [{'altText': 'no address'}]):
            with self.subTest(images=images):
                found = description_sections(TEXT, images)
                self.assertIsNone(found['picture'])
                self.assertEqual(found['pictures'], [])
                self.assertTrue(all(s['picture'] is None for s in found['sections']))

    def test_the_markup_stays_and_a_title_is_plain_text(self):
        found = description_sections('<p>a</p><h2>Light &amp; heat</h2><p>b</p>')
        self.assertIsInstance(found['intro'], SafeString)
        self.assertIsInstance(found['sections'][0]['html'], SafeString)
        self.assertNotIsInstance(found['sections'][0]['title'], SafeString)
        self.assertEqual(found['sections'][0]['title'], 'Light & heat')

    def test_no_text(self):
        self.assertEqual(
            description_sections(None),
            {'intro': '', 'picture': None, 'sections': [], 'pictures': []},
        )
