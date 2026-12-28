"""core.utils.html.split_sections: a long text taken apart at its own headings."""

from __future__ import annotations

from django.test import SimpleTestCase

from core.utils.html import split_sections


class SplitSectionsTests(SimpleTestCase):
    def test_the_text_before_the_first_heading_is_the_intro(self):
        found = split_sections('<p>One.</p><p>Two.</p><h2>Size</h2><p>Three.</p>')
        self.assertEqual(found['intro'], '<p>One.</p><p>Two.</p>')
        self.assertEqual(
            [(s['title'], s['html']) for s in found['sections']], [('Size', '<p>Three.</p>')]
        )

    def test_nothing_is_lost(self):
        text = (
            '<p>a</p><h2>B</h2><ul><li>b</li></ul><h2>C <em>d</em></h2><p>c</p><h3>E</h3><p>e</p>'
        )
        found = split_sections(text)
        again = found['intro'] + ''.join(
            f'<h2>{s["title"]}</h2>{s["html"]}' for s in found['sections']
        )
        self.assertEqual(again, text.replace('<em>d</em>', 'd'))

    def test_a_separator_pasted_from_a_design_tool_moves_no_cut(self):
        text = '<p>One\u2028two\x85</p>\n<h2>First</h2><p>a</p>\n<h2>Second</h2><p>b</p>'
        found = split_sections(text)
        self.assertEqual(found['intro'], '<p>One\u2028two\x85</p>\n')
        self.assertEqual([s['html'] for s in found['sections']], ['<p>a</p>\n', '<p>b</p>'])

    def test_a_section_of_questions_is_told_apart(self):
        text = (
            '<h2>Questions</h2><h3>Is it loud?</h3><p>No.</p><h3>Is it heavy?</h3><p>Yes.</p>'
            '<h2>Care</h2><p>Wipe it.</p><h3>Filters</h3><p>Twice a year.</p>'
        )
        questions, care = split_sections(text)['sections']
        self.assertEqual(
            questions['questions'],
            [
                {'title': 'Is it loud?', 'html': '<p>No.</p>'},
                {'title': 'Is it heavy?', 'html': '<p>Yes.</p>'},
            ],
        )
        self.assertEqual(care['questions'], [])

    def test_words_after_the_last_answer_stay_with_the_page(self):
        """An answer ends where its paragraphs do; a closing note is not part of it."""
        found = split_sections('<h2>Q</h2><h3>A?</h3><p>1</p><h3>B?</h3><p>2</p><hr><p>Note.</p>')
        self.assertEqual(found['sections'][0]['questions'][1]['html'], '<p>2</p>')
        self.assertEqual(found['sections'][0]['after'], '<p>Note.</p>')

    def test_a_heading_inside_something_else_does_not_cut_it(self):
        text = '<blockquote><h2>Quoted</h2><p>x</p></blockquote><p>y</p>'
        self.assertEqual(split_sections(text), {'intro': text, 'sections': []})

    def test_plain_or_empty_text(self):
        self.assertEqual(split_sections(''), {'intro': '', 'sections': []})
        self.assertEqual(split_sections(None), {'intro': '', 'sections': []})
        self.assertEqual(split_sections('Just words.')['intro'], 'Just words.')

    def test_an_entity_in_a_title_is_read_once(self):
        title = split_sections('<h2>Light &amp; heat</h2><p>x</p>')['sections'][0]['title']
        self.assertEqual(title, 'Light & heat')

    def test_an_empty_heading_starts_no_section(self):
        found = split_sections('<p>a</p><h2> </h2><p>b</p>')
        self.assertEqual(found['sections'], [])
        self.assertIn('<p>b</p>', found['intro'])
