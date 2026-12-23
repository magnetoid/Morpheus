"""Series pages in reading order, and a book by several people on each one's page."""

# ruff: noqa: PLC0415
from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.book_product.models import BookProduct
from plugins.installed.catalog.models import Product


def _book(slug, **book_kw):
    p = Product.objects.create(
        name=slug.replace('-', ' ').title(),
        slug=slug,
        sku=slug.upper(),
        price=Money(Decimal('10.00'), 'USD'),
        product_type='simple',
        status='active',
    )
    return BookProduct.objects.create(product=p, **book_kw)


class SeriesOrderTests(TestCase):
    def _order(self, *slugs):
        body = self.client.get('/series/saga/').content.decode()
        return sorted(slugs, key=lambda s: body.index(f'/products/{s}/'))

    def test_book_ten_comes_after_book_two(self):
        _book('saga-ten', series='Saga', series_position='10')
        _book('saga-two', series='Saga', series_position='2')
        _book('saga-one', series='Saga', series_position='1')
        self.assertEqual(
            self._order('saga-ten', 'saga-two', 'saga-one'), ['saga-one', 'saga-two', 'saga-ten']
        )

    def test_written_positions_and_half_steps(self):
        _book('saga-b10', series='Saga', series_position='Book 10')
        _book('saga-b2', series='Saga', series_position='Book 2')
        _book('saga-b25', series='Saga', series_position='2.5')
        self.assertEqual(
            self._order('saga-b10', 'saga-b2', 'saga-b25'), ['saga-b2', 'saga-b25', 'saga-b10']
        )

    def test_a_book_without_a_position_comes_last(self):
        _book('saga-none', series='Saga', series_position='')
        _book('saga-first', series='Saga', series_position='1')
        self.assertEqual(self._order('saga-none', 'saga-first'), ['saga-first', 'saga-none'])


class AuthorNamesTests(TestCase):
    def test_names_split_on_and_ampersand_and_semicolon_only(self):
        from plugins.installed.book_product.compat import author_names

        self.assertEqual(
            author_names('Mark Twain and Charles Dudley Warner'),
            ['Mark Twain', 'Charles Dudley Warner'],
        )
        self.assertEqual(author_names('Hesiod & Homer'), ['Hesiod', 'Homer'])
        self.assertEqual(
            author_names('McPherson, William; Henderson, William Edwards'),
            ['McPherson, William', 'Henderson, William Edwards'],
        )
        # A comma is part of a name ("Dickens, Charles", "Campbell, Jr.").
        self.assertEqual(author_names('Dickens, Charles'), ['Dickens, Charles'])
        self.assertEqual(author_names('John W. Campbell, Jr.'), ['John W. Campbell, Jr.'])
        # "and" inside a name is not a separator.
        self.assertEqual(author_names('Alexander Anderson'), ['Alexander Anderson'])
        self.assertEqual(author_names(''), [])


class MultiAuthorPageTests(TestCase):
    def setUp(self):
        _book('gilded-age', author='Mark Twain and Charles Dudley Warner')
        _book('tom-sawyer', author='Mark Twain')

    def test_each_author_page_lists_the_shared_book(self):
        twain = self.client.get('/author/mark-twain/')
        self.assertEqual(twain.status_code, 200)
        self.assertContains(twain, '/products/gilded-age/')
        self.assertContains(twain, '/products/tom-sawyer/')
        warner = self.client.get('/author/charles-dudley-warner/')
        self.assertEqual(warner.status_code, 200)
        self.assertContains(warner, '/products/gilded-age/')
        self.assertNotContains(warner, '/products/tom-sawyer/')

    def test_the_old_combined_page_still_answers(self):
        r = self.client.get('/author/mark-twain-and-charles-dudley-warner/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '/products/gilded-age/')

    def test_the_authors_list_names_each_person_once(self):
        from plugins.installed.book_product.compat import (
            distinct_active_values,
            distinct_values,
        )

        for names in (distinct_values('author'), distinct_active_values('author')):
            self.assertEqual(names, ['Charles Dudley Warner', 'Mark Twain'])

    def test_the_authors_index_counts_shared_books_for_each_person(self):
        body = self.client.get('/authors/').content.decode()
        self.assertIn('aria-label="Mark Twain — 2 books"', body)
        self.assertIn('aria-label="Charles Dudley Warner — 1 book"', body)

    def test_a_name_inside_another_is_no_match(self):
        from plugins.installed.book_product.compat import product_ids_for

        _book('twain-studies', author='Mark Twainson')
        ids = set(product_ids_for('author', 'Mark Twain'))
        slugs = set(Product.objects.filter(id__in=ids).values_list('slug', flat=True))
        self.assertEqual(slugs, {'gilded-age', 'tom-sawyer'})
