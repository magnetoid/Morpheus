"""Linda reads and sets where books may be sold (v0.205.0)."""

from __future__ import annotations

from django.test import TestCase

from morpheus.core import ToolError
from plugins.installed.book_product import agent_tools as tools
from plugins.installed.book_product.models import BookProduct, BookTaxonomyTerm
from plugins.installed.book_product.tests.test_sale_rules import make_book


def run(t, **kwargs):
    return t.handler(**kwargs).output


class ReadTests(TestCase):
    def test_sale_countries_reads_rule_and_suggestion(self):
        make_book(
            'styles', sale_rule='only', sale_countries=['US'], sale_rule_note='By hand.',
            author_death_year=1976, first_published_year=1920,
        )  # fmt: skip
        out = run(tools.sale_countries_tool, slug='styles')
        self.assertEqual(out['rule'], 'only')
        self.assertEqual(out['countries'], ['US'])
        self.assertEqual(out['note'], 'By hand.')
        self.assertEqual(out['suggestion']['countries'], ['US'])
        self.assertTrue(out['suggestion']['complete'])

    def test_unknown_slug(self):
        with self.assertRaises(ToolError):
            run(tools.sale_countries_tool, slug='nope')

    def test_authors_without_death_year(self):
        make_book('a', author='Agatha Christie')
        make_book('b', author='Agatha Christie')
        make_book('c', author='H. G. Wells', author_death_year=1946)
        make_book('d', author='Jane Austen')
        BookTaxonomyTerm.objects.create(
            taxonomy='author', slug='jane-austen', name='Jane Austen', death_year=1817
        )
        out = run(tools.authors_without_death_year_tool)
        self.assertEqual(out['authors'], [{'author': 'Agatha Christie', 'books': 2}])

    def test_sale_rules_to_review(self):
        make_book('unset', author_death_year=1976, first_published_year=1920)
        make_book(
            'narrow', sale_rule='only', sale_countries=['US'],
            author_death_year=1900, first_published_year=1890,
        )  # fmt: skip
        make_book('fine', sale_rule='everywhere')
        out = run(tools.sale_rules_to_review_tool)
        self.assertEqual([b['slug'] for b in out['not_set']], ['unset'])
        self.assertEqual([b['slug'] for b in out['suggestion_allows_more']], ['narrow'])


class WriteTests(TestCase):
    def test_writes_need_approval(self):
        for t in (
            tools.set_sale_countries_tool,
            tools.set_author_death_years_tool,
            tools.apply_sale_suggestions_tool,
        ):
            self.assertTrue(t.requires_approval, t.name)
            self.assertEqual(t.scopes, ['catalog.write'])
        for t in (
            tools.sale_countries_tool,
            tools.authors_without_death_year_tool,
            tools.sale_rules_to_review_tool,
        ):
            self.assertFalse(t.requires_approval, t.name)
            self.assertEqual(t.scopes, ['catalog.read'])

    def test_set_sale_countries(self):
        book = make_book('styles')
        out = run(
            tools.set_sale_countries_tool,
            slug='styles', rule='except', countries=['eu', 'GB'], confirmed=True,
        )  # fmt: skip
        book.refresh_from_db()
        self.assertEqual(book.sale_rule, 'except')
        self.assertIn('DE', book.sale_countries)
        self.assertIn('GB', book.sale_countries)
        self.assertEqual(out['rule'], 'except')
        self.assertIn('Linda', book.sale_rule_note)

    def test_set_refuses_unknown_code(self):
        book = make_book('styles')
        with self.assertRaises(ToolError):
            run(
                tools.set_sale_countries_tool,
                slug='styles', rule='only', countries=['US', 'Narnia'], confirmed=True,
            )  # fmt: skip
        with self.assertRaises(ToolError):
            run(tools.set_sale_countries_tool, slug='styles', rule='sometimes', confirmed=True)
        with self.assertRaises(ToolError):
            run(tools.set_sale_countries_tool, slug='styles', rule='except', confirmed=True)
        book.refresh_from_db()
        self.assertEqual(book.sale_rule, '')

    def test_set_without_confirmation_writes_nothing(self):
        book = make_book('styles')
        with self.assertRaises(ToolError):
            run(tools.set_sale_countries_tool, slug='styles', rule='everywhere')
        book.refresh_from_db()
        self.assertEqual(book.sale_rule, '')

    def test_set_author_death_years(self):
        make_book('a', author='Agatha Christie')
        out = run(
            tools.set_author_death_years_tool,
            entries=[
                {'author': 'Agatha Christie', 'year': 1976},
                {'author': 'Aristotle', 'year': -322},
                {'author': '', 'year': 1900},
            ],
            confirmed=True,
        )
        self.assertEqual(out['saved'], ['Agatha Christie', 'Aristotle'])
        self.assertEqual(len(out['skipped']), 1)
        self.assertEqual(
            BookTaxonomyTerm.objects.get(taxonomy='author', slug='agatha-christie').death_year, 1976
        )
        self.assertEqual(
            BookTaxonomyTerm.objects.get(taxonomy='author', slug='aristotle').death_year, -322
        )

    def test_apply_sale_suggestions(self):
        make_book('ready', author_death_year=1976, first_published_year=1920)
        make_book('missing', first_published_year=1920)
        out = run(tools.apply_sale_suggestions_tool, confirmed=True)
        self.assertEqual(out['set'], ['Ready'])
        self.assertEqual([name for name, _ in out['skipped']], ['Missing'])
        self.assertEqual(BookProduct.objects.get(product__slug='ready').sale_rule, 'only')

    def test_apply_to_named_books(self):
        make_book('ready', author_death_year=1976, first_published_year=1920)
        make_book('other', author_death_year=1976, first_published_year=1920)
        out = run(tools.apply_sale_suggestions_tool, slugs=['other'], confirmed=True)
        self.assertEqual(out['set'], ['Other'])
        self.assertEqual(BookProduct.objects.get(product__slug='ready').sale_rule, '')


class RegisteredTests(TestCase):
    def test_tools_are_contributed(self):
        from plugins.registry import app_registry  # noqa: PLC0415

        names = {t.name for t in app_registry.get('book_product').contribute_agent_tools()}
        self.assertLessEqual(
            {
                'books.sale_countries',
                'books.set_sale_countries',
                'books.authors_without_death_year',
                'books.set_author_death_years',
                'books.apply_sale_suggestions',
                'books.sale_rules_to_review',
            },
            names,
        )
