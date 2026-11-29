"""dot_books' home page has a "Newest added" rail, and "Notable" (owner, 2026-11-29).

The home page led with "New & notable", which is the featured books: nothing on
it showed what had just reached the shop. The storefront now hands a theme the
products added last (``newest_products``, read only by a theme that shows them),
dot_books lists them in a rail of their own, and the featured rail is "Notable".
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from djmoney.money import Money

from themes.test_head_contract import _activate_theme


def _book(slug, *, days_old=0, **fields):
    from plugins.installed.catalog.models import Product

    product = Product.objects.create(
        name=slug.replace('-', ' ').title(),
        slug=slug,
        sku=slug.upper(),
        price=Money(Decimal('9.00'), 'USD'),
        **{'status': 'active', **fields},
    )
    if days_old:
        Product.objects.filter(pk=product.pk).update(
            created_at=timezone.now() - timedelta(days=days_old)
        )
    return product


class NewestProductsTests(TestCase):
    def test_the_products_added_last_come_newest_first(self):
        from plugins.installed.storefront.views.home import _newest_products

        _book('rail-old', days_old=30)
        _book('rail-new')
        _book('rail-middle', days_old=3)
        _book('rail-draft', status='draft')
        _book('rail-tour', product_type='service')

        slugs = [p.slug for p in _newest_products()]

        self.assertEqual(slugs, ['rail-new', 'rail-middle', 'rail-old'])

    def test_the_rail_is_a_dozen_at_most_and_costs_no_query_per_book(self):
        from plugins.installed.storefront.views.home import _newest_products

        for n in range(14):
            _book(f'rail-many-{n:02d}', days_old=n)

        with CaptureQueriesContext(connection) as queries:
            newest = _newest_products()

        self.assertEqual(len(newest), 12)
        self.assertEqual(newest[0].slug, 'rail-many-00')
        # The products and their images, however many books the rail holds.
        self.assertLessEqual(len(queries), 3, [q['sql'][:80] for q in queries])


class DotBooksHomeRailsTests(TestCase):
    def setUp(self):
        _activate_theme(self, 'dot_books')

    def test_the_home_page_lists_the_newest_books_in_their_own_rail(self):
        _book('rail-latest-arrival')
        _book('rail-earlier-arrival', days_old=5)
        _book('rail-featured-classic', days_old=90, is_featured=True)

        html = self.client.get('/').content.decode()

        self.assertIn('Newest added', html)
        rail = html.split('data-newest-rail', 1)[1].split('</section>', 1)[0]
        first, second = (
            rail.index('/products/rail-latest-arrival/'),
            rail.index('/products/rail-earlier-arrival/'),
        )
        self.assertLess(first, second)
        self.assertIn('href="/products/?sort=newest"', html)

    def test_a_book_sold_in_several_editions_shows_its_cheapest_edition(self):
        # A book's own price is 0 and its editions carry the prices: the rail
        # must say "From $8.00", as the product page and the listing do.
        from plugins.installed.catalog.models import ProductVariant

        book = _book('rail-two-editions', product_type='variable')
        Product = type(book)
        Product.objects.filter(pk=book.pk).update(price=Money(Decimal('0.00'), 'USD'))
        for name, price in (('E-book', '8.00'), ('Paperback', '14.00')):
            ProductVariant.objects.create(
                product=book,
                name=name,
                sku=f'RAIL-{name.upper()}',
                price=Money(Decimal(price), 'USD'),
            )

        html = self.client.get('/').content.decode()

        rail = html.split('data-newest-rail', 1)[1].split('</section>', 1)[0]
        card = rail.split('/products/rail-two-editions/', 1)[1].split('data-product-card', 1)[0]
        self.assertIn('$8.00', card)
        self.assertNotIn('$0.00', card)
        self.assertIn('From', card)

    def test_the_featured_rail_is_called_notable(self):
        _book('rail-featured-classic', is_featured=True)

        html = self.client.get('/').content.decode()

        self.assertIn('>Notable<span', html)
        self.assertNotIn('New &amp; notable', html)
        self.assertNotIn('New & notable', html)

    def test_a_shop_with_no_books_shows_no_newest_rail(self):
        html = self.client.get('/').content.decode()
        self.assertNotIn('data-newest-rail', html)
        self.assertNotIn('Newest added', html)


class OtherThemesTests(TestCase):
    def test_a_theme_without_the_rail_runs_no_query_for_it(self):
        from plugins.installed.catalog.models import Product

        _activate_theme(self, 'supernatural_shop')
        _book('rail-unused')

        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get('/').status_code, 200)

        newest = [
            q['sql']
            for q in queries
            if Product._meta.db_table in q['sql']
            and 'ORDER BY' in q['sql']
            and 'LIMIT 12' in q['sql']
        ]
        self.assertEqual(newest, [])
