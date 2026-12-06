"""Entering where a book may be sold: the book card, the author page, the product
list's "Sold in" column and its bulk action (v0.205.0)."""

from __future__ import annotations

import re

from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.test import TestCase
from django.urls import reverse

from plugins.installed.book_product import territories
from plugins.installed.book_product.dashboard import save_book_fields
from plugins.installed.book_product.models import BookProduct, BookTaxonomyTerm
from plugins.installed.book_product.sale_admin import apply_suggestions, parse_countries
from plugins.installed.book_product.tests.test_sale_rules import make_book


def _post(**fields) -> QueryDict:
    q = QueryDict(mutable=True)
    q.update({'book_submitted': '1', 'book_sale_submitted': '1', **fields})
    return q


class _Staff(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username='rights', email='rights@example.test', password='x', is_staff=True
        )
        user.is_superuser = True
        user.save()
        self.client.force_login(user)


class CardSaveTests(TestCase):
    def test_card_saves_rule_and_countries(self):
        book = make_book()
        save_book_fields(
            book.product,
            _post(
                book_sale_rule='only',
                book_sale_countries='us, ca',
                book_first_published_year='1920',
                book_author_death_year='1976',
            ),
        )
        book.refresh_from_db()
        self.assertEqual(book.sale_rule, 'only')
        self.assertEqual(book.sale_countries, ['CA', 'US'])
        self.assertEqual(book.first_published_year, 1920)
        self.assertEqual(book.author_death_year, 1976)
        self.assertIn('by hand', book.sale_rule_note)

    def test_card_saving_without_the_section_keeps_the_rule(self):
        book = make_book(sale_rule='only', sale_countries=['US'], first_published_year=1920)
        q = QueryDict(mutable=True)
        q.update({'book_submitted': '1', 'author': 'Someone'})
        save_book_fields(book.product, q)
        book.refresh_from_db()
        self.assertEqual((book.sale_rule, book.sale_countries), ('only', ['US']))
        self.assertEqual(book.first_published_year, 1920)

    def test_group_shortcut_expands(self):
        book = make_book()
        save_book_fields(book.product, _post(book_sale_rule='except', book_sale_countries='EU, GB'))
        book.refresh_from_db()
        self.assertEqual(set(book.sale_countries), set(territories.EU) | {'GB'})

    def test_suggested_note_is_kept(self):
        book = make_book()
        save_book_fields(
            book.product,
            _post(
                book_sale_rule='only',
                book_sale_countries='US',
                book_sale_rule_note='US: first published in 1920.',
            ),
        )
        book.refresh_from_db()
        self.assertEqual(book.sale_rule_note, 'US: first published in 1920.')

    def test_contributor_death_years(self):
        book = make_book(contributors=[{'role': 'Translator', 'name': 'T'}])
        save_book_fields(book.product, _post(book_contributor_died_0='1990'))
        book.refresh_from_db()
        self.assertEqual(book.contributors[0]['died'], 1990)

    def test_bce_years(self):
        book = make_book()
        save_book_fields(book.product, _post(book_author_death_year='-322'))
        book.refresh_from_db()
        self.assertEqual(book.author_death_year, -322)


class CardRenderTests(_Staff):
    def test_the_card_names_each_control_once(self):
        book = make_book(contributors=[{'role': 'Illustrator', 'name': 'I'}])
        body = self.client.get(f'/dashboard/products/{book.product_id}/').content.decode()
        for name in (
            'book_sale_submitted',
            'book_sale_rule',
            'book_sale_countries',
            'book_sale_rule_note',
            'book_first_published_year',
            'book_author_death_year',
            'book_contributor_died_0',
        ):
            controls = re.findall(rf'<(?:input|select|textarea)\b[^>]*\bname="{name}"', body)
            self.assertEqual(len(controls), 1, name)
        self.assertIn('data-book-sale-suggest', body)


class AuthorPageTests(_Staff):
    def test_author_page_saves_death_year(self):
        url = reverse('book_product_dashboard:taxonomy_edit', args=['author', 'h-g-wells'])
        self.client.post(url, {'name': 'H. G. Wells', 'death_year': '1946'})
        term = BookTaxonomyTerm.objects.get(taxonomy='author', slug='h-g-wells')
        self.assertEqual(term.death_year, 1946)
        self.assertIn('name="death_year"', self.client.get(url).content.decode())

    def test_publisher_page_has_no_death_year(self):
        url = reverse('book_product_dashboard:taxonomy_edit', args=['publisher', 'penguin'])
        self.assertNotIn('name="death_year"', self.client.get(url).content.decode())


class SuggestionEndpointTests(_Staff):
    def test_suggestion_endpoint_uses_query_years(self):
        book = make_book()
        url = reverse('book_product_dashboard:sale_suggestion', args=[book.product_id])
        data = self.client.get(url, {'first': '1920', 'death': '1976'}).json()
        self.assertEqual(data['countries'], ['US'])
        self.assertTrue(data['complete'])
        book.refresh_from_db()
        self.assertEqual(book.sale_rule, '')  # nothing saved

    def test_suggestion_endpoint_is_staff_only(self):
        book = make_book()
        self.client.logout()
        url = reverse('book_product_dashboard:sale_suggestion', args=[book.product_id])
        self.assertEqual(self.client.get(url).status_code, 302)


class BulkApplyTests(_Staff):
    def test_bulk_sets_only_unset_complete_books(self):
        ready = make_book('ready', author_death_year=1976, first_published_year=1920)
        incomplete = make_book('incomplete', first_published_year=1920)
        decided = make_book('decided', sale_rule='everywhere', author_death_year=1976)
        result = apply_suggestions([b.product for b in (ready, incomplete, decided)])
        self.assertEqual(result['set'], ['Ready'])
        self.assertEqual([name for name, _ in result['skipped']], ['Incomplete', 'Decided'])
        ready.refresh_from_db()
        self.assertEqual((ready.sale_rule, ready.sale_countries), ('only', ['US']))
        self.assertIn('US', ready.sale_rule_note)
        incomplete.refresh_from_db()
        decided.refresh_from_db()
        self.assertEqual(incomplete.sale_rule, '')
        self.assertEqual(decided.sale_rule, 'everywhere')

    def test_bulk_view(self):
        ready = make_book('ready', author_death_year=1976, first_published_year=1920)
        url = reverse('book_product_dashboard:apply_sale_suggestions')
        response = self.client.post(url, {'ids': [str(ready.product_id)]}, follow=True)
        self.assertContains(response, '1 set')
        self.assertEqual(BookProduct.objects.get(pk=ready.pk).sale_rule, 'only')


class SoldInColumnTests(_Staff):
    def _body(self) -> str:
        return self.client.get('/dashboard/products/').content.decode()

    def test_column_shows_the_rule(self):
        make_book('usonly', sale_rule='only', sale_countries=['US'], author_death_year=1976)
        body = self._body()
        self.assertIn('data-col="sold_in"', body)
        self.assertIn('Only US', body)
        self.assertIn('Apply the suggestion', body)

    def test_column_shows_marker_when_suggestion_allows_more(self):
        make_book(
            'oldbook',
            sale_rule='only',
            sale_countries=['US'],
            author_death_year=1900,
            first_published_year=1890,
        )
        self.assertIn('Suggestion allows more', self._body())

    def test_not_set(self):
        make_book('plain')
        self.assertIn('Not set', self._body())


class CountryEntryTests(TestCase):
    def test_names_and_codes(self):
        codes, unknown = parse_countries('Canada, south korea; us de, EU')
        self.assertLessEqual({'CA', 'KR', 'US', 'DE', 'FR'}, set(codes))
        self.assertEqual(unknown, [])
        self.assertEqual(parse_countries('ZZ, EN, Narnia'), ([], ['ZZ', 'EN', 'Narnia']))

    def test_a_mistyped_country_keeps_the_old_rule(self):
        book = make_book(sale_rule='except', sale_countries=['DE'])
        for text in ('CA, Narnia', ''):
            save_book_fields(book.product, _post(book_sale_rule='except', book_sale_countries=text))
            book.refresh_from_db()
            self.assertEqual((book.sale_rule, book.sale_countries), ('except', ['DE']), text)

    def test_an_impossible_year_is_left_out(self):
        book = make_book()
        save_book_fields(book.product, _post(book_author_death_year='99999'))
        book.refresh_from_db()
        self.assertIsNone(book.author_death_year)


class ContributorEntryTests(_Staff):
    def test_the_card_adds_and_removes_a_translator(self):
        book = make_book()
        save_book_fields(
            book.product,
            _post(book_person_name='Ann', book_person_role='translator', book_person_died='1990'),
        )
        book.refresh_from_db()
        self.assertEqual(book.contributors, [{'role': 'translator', 'name': 'Ann', 'died': 1990}])
        save_book_fields(
            book.product, _post(book_contributor_name_0='', book_contributor_died_0='')
        )
        book.refresh_from_db()
        self.assertEqual(book.contributors, [])

    def test_suggest_hears_the_unsaved_person(self):
        book = make_book(author_death_year=1817, first_published_year=1813)
        url = reverse('book_product_dashboard:sale_suggestion', args=[book.product_id])
        data = self.client.get(url, {'person_name': 'Ann', 'person_role': 'translator'}).json()
        self.assertEqual((data['countries'], data['complete']), ([], False))
