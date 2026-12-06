"""The suggestion of where a book may be sold, from its years (v0.205.0).

It must never suggest a country where the book may still be protected.
"""

from __future__ import annotations

from datetime import date

from django.test import TestCase

from plugins.installed.book_product import territories
from plugins.installed.book_product.models import BookTaxonomyTerm
from plugins.installed.book_product.sale_suggestion import suggest
from plugins.installed.book_product.tests.test_sale_rules import make_book

TODAY = date(2026, 12, 6)
LIFE = set(territories.LIFE_PLUS)


class TerritoryTests(TestCase):
    def test_groups(self):
        self.assertEqual(len(territories.EU), 27)
        self.assertEqual(territories.EEA, territories.EU | {'IS', 'LI', 'NO'})
        self.assertEqual(territories.LIFE_PLUS, territories.EEA | {'GB', 'CH'})
        self.assertEqual(territories.term_years('ES', 1950), 80)
        self.assertEqual(territories.term_years('ES', 1990), 70)
        self.assertEqual(territories.term_years('DE', 1950), 70)


class SuggestionTests(TestCase):
    def test_christie_1920_is_us_only(self):
        book = make_book(
            author='Agatha Christie', author_death_year=1976, first_published_year=1920
        )
        result = suggest(book, today=TODAY)
        self.assertEqual(result.countries, ('US',))
        self.assertTrue(result.complete)
        self.assertIn('not legal advice', result.note)

    def test_christie_1934_is_nowhere(self):
        book = make_book(author_death_year=1976, first_published_year=1934)
        result = suggest(book, today=TODAY)
        self.assertEqual(result.countries, ())
        self.assertTrue(result.complete)

    def test_milne_becomes_free_in_2027(self):
        book = make_book(author_death_year=1956, first_published_year=1926)
        self.assertEqual(suggest(book, today=TODAY).countries, ('US',))
        later = set(suggest(book, today=date(2027, 1, 1)).countries)
        # Spain gives authors who died before 1987 eighty years: Milne is free there in 2037.
        self.assertEqual(later, (LIFE - {'ES'}) | {'US'})

    def test_spain_needs_80_years_before_1987(self):
        book = make_book(author_death_year=1950, first_published_year=1949)
        result = set(suggest(book, today=TODAY).countries)
        self.assertEqual(result, LIFE - {'ES'})

    def test_translator_blocks_us_and_counts_for_life(self):
        book = make_book(
            author_death_year=1900,
            first_published_year=1890,
            contributors=[{'role': 'Translator', 'name': 'T', 'died': 1990}],
        )
        result = suggest(book, today=TODAY)
        self.assertEqual(result.countries, ())
        # The US is the merchant's call, so nothing may be written unattended.
        self.assertFalse(result.complete)

    def test_translator_without_a_year_is_incomplete(self):
        book = make_book(
            author_death_year=1900,
            first_published_year=1890,
            contributors=[{'role': 'translator', 'name': 'T'}],
        )
        result = suggest(book, today=TODAY)
        self.assertFalse(result.complete)
        self.assertIn('T', result.note)

    def test_missing_years_are_incomplete(self):
        result = suggest(make_book(first_published_year=1900), today=TODAY)
        self.assertFalse(result.complete)
        self.assertIn('death', result.note)
        self.assertEqual(result.countries, ('US',))

    def test_bce_author(self):
        result = suggest(make_book(author='Aristotle', author_death_year=-322), today=TODAY)
        self.assertEqual(set(result.countries), LIFE)
        self.assertFalse(result.complete)  # no first publication year
        self.assertIn('first published', result.note)

    def test_falls_back_to_the_edition_date(self):
        book = make_book(author_death_year=1976, publication_date=date(1925, 3, 1))
        self.assertIn('US', suggest(book, today=TODAY).countries)

    def test_reads_the_authors_page(self):
        BookTaxonomyTerm.objects.create(
            taxonomy='author', slug='h-g-wells', name='H. G. Wells', death_year=1946
        )
        book = make_book(author='H. G. Wells', first_published_year=1895)
        result = suggest(book, today=TODAY)
        self.assertTrue(result.complete)
        self.assertIn('DE', result.countries)
        self.assertIn('US', result.countries)

    def test_france_is_flagged(self):
        book = make_book(author_death_year=1900, first_published_year=1950)
        self.assertIn('France', suggest(book, today=TODAY).note)

    def test_a_modern_edition_date_says_nothing_about_the_us(self):
        book = make_book(author_death_year=1817, publication_date=date(2024, 1, 1))
        result = suggest(book, today=TODAY)
        self.assertFalse(result.complete)
        self.assertIn('first published', result.note)

    def test_a_linked_translation_needs_its_translator(self):
        original = make_book('original', author_death_year=1910, first_published_year=1869)
        book = make_book(
            'translated',
            author_death_year=1910,
            first_published_year=1869,
            translation_of=original,
        )
        result = suggest(book, today=TODAY)
        self.assertEqual(result.countries, ())
        self.assertFalse(result.complete)
        self.assertIn('translator', result.note)

    def test_the_note_says_when_no_translator_is_recorded(self):
        book = make_book(author_death_year=1817, first_published_year=1813)
        self.assertIn('No translator', suggest(book, today=TODAY).note)
