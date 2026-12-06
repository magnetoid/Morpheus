"""A book stores where it may be sold, and answers PRODUCT_SALE_COUNTRIES (v0.205.0)."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from core.sale_countries import SaleRule, rule_for
from plugins.installed.book_product.models import BookProduct, BookTaxonomyTerm
from plugins.installed.book_product.sale_rules import author_death_year
from plugins.installed.catalog.models import Product
from plugins.registry import app_registry


def make_book(slug='styles', **book_fields) -> BookProduct:
    product = Product.objects.create(
        name=slug.title(),
        slug=slug,
        sku=slug.upper(),
        status='active',
        price=Money(Decimal('9.00'), 'USD'),
    )
    return BookProduct.objects.create(product=product, **book_fields)


class SaleRuleAnswerTests(TestCase):
    def test_unset_rule_answers_nothing(self):
        book = make_book(author='Agatha Christie')
        self.assertEqual(book.sale_rule, '')
        self.assertIsNone(rule_for(book.product_id))

    def test_only_rule_answers(self):
        book = make_book(sale_rule='only', sale_countries=['us'])
        self.assertEqual(rule_for(book.product_id), SaleRule('only', frozenset({'US'})))

    def test_except_and_everywhere(self):
        book = make_book(sale_rule='except', sale_countries=['DE', 'GB'])
        self.assertEqual(rule_for(book.product_id), SaleRule('except', frozenset({'DE', 'GB'})))
        everywhere = make_book('free', sale_rule='everywhere')
        self.assertEqual(rule_for(everywhere.product_id), SaleRule('everywhere', frozenset()))

    def test_a_product_that_is_no_book_answers_nothing(self):
        product = Product.objects.create(
            name='Mug', slug='mug', sku='MUG', status='active', price=Money(Decimal('5'), 'USD')
        )
        self.assertIsNone(rule_for(product.pk))

    def test_disabled_app_answers_nothing(self):
        book = make_book(sale_rule='only', sale_countries=['US'])
        if 'book_product' in app_registry._active:
            app_registry._active.discard('book_product')
            self.addCleanup(app_registry._active.add, 'book_product')
        self.assertIsNone(rule_for(book.product_id))


class AuthorDeathYearTests(TestCase):
    def test_author_death_year_falls_back_to_the_term(self):
        BookTaxonomyTerm.objects.create(
            taxonomy='author', slug='agatha-christie', name='Agatha Christie', death_year=1976
        )
        book = make_book(author='Agatha Christie')
        self.assertEqual(author_death_year(book), 1976)

    def test_book_year_wins_over_the_term(self):
        BookTaxonomyTerm.objects.create(
            taxonomy='author', slug='agatha-christie', name='Agatha Christie', death_year=1976
        )
        book = make_book(author='Agatha Christie', author_death_year=1975)
        self.assertEqual(author_death_year(book), 1975)

    def test_bce_year_and_no_year(self):
        self.assertEqual(author_death_year(make_book('poetics', author_death_year=-322)), -322)
        self.assertIsNone(author_death_year(make_book('anon', author='Anonymous')))
