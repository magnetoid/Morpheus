"""The Products list's Stock column and its number changed on the row (v0.250.0)."""

from __future__ import annotations

import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase

from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.inventory.models import StockLevel, StockMovement, Warehouse

LIST = '/dashboard/products/'


def _url(product) -> str:
    return f'/dashboard/inventory/quick/{product.pk}/'


class QuickStockTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username='owner', email='owner@example.test', password='x', is_staff=True
        )
        self.client.force_login(user)
        self.main = Warehouse.objects.create(name='Depot North', code='MAIN', is_default=True)

    def product(self, slug, quantity=None, *, reserved=0, **extra):
        product = Product.objects.create(
            name=slug.title(), slug=slug, sku=slug.upper(), price=5, **extra
        )
        if quantity is not None:
            StockLevel.objects.create(
                variant=ProductVariant.objects.create(product=product, name='Default', sku=slug),
                warehouse=self.main,
                quantity=quantity,
                reserved_quantity=reserved,
            )
        return product

    def cell(self, product) -> str:
        body = self.client.get(LIST).content.decode()
        rows = [r for r in re.findall(r'<tr\b.*?</tr>', body, flags=re.S) if str(product.pk) in r]
        self.assertEqual(len(rows), 1)
        found = re.search(r'<td data-col="stock">(.*?)</td>', rows[0], flags=re.S)
        self.assertIsNotNone(found, 'no Stock cell')
        return found.group(1)

    def test_a_product_counted_in_one_place_is_changed_on_its_row(self):
        product = self.product('lantern', 14, reserved=2)
        cell = self.cell(product)
        self.assertIn(f'data-quick="{_url(product)}"', cell)
        self.assertIn('data-quick-value="14"', cell)
        self.assertIn('2 held', cell)
        answer = self.client.post(_url(product), {'value': '20', 'was': '14'})
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.json()['value'], '20')
        self.assertEqual(StockLevel.objects.get(variant__product=product).quantity, 20)
        moved = StockMovement.objects.get()
        self.assertIn('Products list', moved.notes)
        self.assertEqual(moved.quantity_change, 6)

    def test_the_first_count_makes_the_stock_row(self):
        product = self.product('mug')
        self.assertIn('data-quick-value=""', self.cell(product))
        answer = self.client.post(_url(product), {'value': '3', 'was': ''})
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(StockLevel.objects.get(variant__product=product).quantity, 3)

    def test_a_number_that_moved_meanwhile_is_not_overwritten(self):
        product = self.product('rope', 5)
        answer = self.client.post(_url(product), {'value': '9', 'was': '6'})
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(answer.json()['value'], '5')
        self.assertEqual(StockLevel.objects.get(variant__product=product).quantity, 5)

    def test_what_is_no_whole_number_is_refused(self):
        product = self.product('tarp', 5)
        for typed in ('', '-1', '2.5', 'ten'):
            answer = self.client.post(_url(product), {'value': typed, 'was': '5'})
            self.assertEqual(answer.status_code, 400, typed)
        self.assertEqual(StockLevel.objects.get(variant__product=product).quantity, 5)

    def test_one_counted_in_two_places_links_to_the_stock_page(self):
        product = self.product('tent', 5)
        second = Warehouse.objects.create(name='Depot South', code='S')
        StockLevel.objects.create(
            variant=product.variants.get(), warehouse=second, quantity=2, reserved_quantity=0
        )
        cell = self.cell(product)
        self.assertNotIn('data-quick', cell)
        self.assertIn('/dashboard/apps/inventory/stock/?q=TENT', cell)
        self.assertIn('>7<', cell)
        answer = self.client.post(_url(product), {'value': '9', 'was': '7'})
        self.assertEqual(answer.status_code, 400)

    def variants(self, product, *kinds):
        return [
            ProductVariant.objects.create(
                product=product, name=f'{kind} {n}', sku=f'{product.slug}-{n}', variant_type=kind
            )
            for n, kind in enumerate(kinds)
        ]

    def test_one_counted_size_is_not_the_whole_product(self):
        shirt = self.product('shirt', product_type='variable')
        medium = self.variants(shirt, 'physical', 'physical', 'physical')[1]
        StockLevel.objects.create(variant=medium, warehouse=self.main, quantity=14)
        cell = self.cell(shirt)
        self.assertNotIn('data-quick', cell)
        self.assertIn('/dashboard/apps/inventory/stock/?q=SHIRT', cell)
        answer = self.client.post(_url(shirt), {'value': '0', 'was': '14'})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(StockLevel.objects.get().quantity, 14)

    def test_a_download_or_several_editions_take_no_first_count(self):
        """A stock row on a download would sell it out."""
        self.product('lamp', 1)
        ebook, both, book = (self.product(s) for s in ('ebook', 'both', 'book'))
        self.variants(ebook, 'digital')
        self.variants(both, 'physical', 'physical')
        self.variants(book, 'physical')
        for product in (ebook, both):
            self.assertNotIn('data-quick', self.cell(product))
            answer = self.client.post(_url(product), {'value': '9', 'was': ''})
            self.assertEqual(answer.status_code, 400, product.slug)
        self.assertEqual(StockLevel.objects.count(), 1)
        self.assertIn('data-quick', self.cell(book))

    def test_a_bundle_is_counted_by_what_is_in_it(self):
        from plugins.installed.catalog.bundles import set_components  # noqa: PLC0415

        part = self.product('candle', 3)
        kit = self.product('kit', 14, product_type='bundle')
        self.assertIn('data-quick-value="14"', self.cell(kit))  # nothing in it yet
        set_components(kit, [{'code': part.sku, 'quantity': 1}])
        cell = self.cell(kit)
        self.assertNotIn('data-quick', cell)
        self.assertNotIn('14', cell)
        answer = self.client.post(_url(kit), {'value': '0', 'was': '14'})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(StockLevel.objects.get(variant__product=kit).quantity, 14)

    def test_a_role_the_stock_page_is_closed_to_has_no_column(self):
        self.product('axe', 5)
        with (
            patch('core.authz.enforcement_mode', return_value='enforce'),
            patch(
                'core.authz.has_capability', side_effect=lambda user, c, **k: c != 'inventory.read'
            ),
        ):
            body = self.client.get(LIST).content.decode()
        self.assertIn('data-quick-column="price"', body)
        self.assertNotIn('data-col="stock"', body)

    def test_what_counts_no_stock_has_nothing_to_change(self):
        self.product('lamp', 1)  # so the page has the column
        for slug, extra in (
            ('download', {'product_type': 'digital'}),
            ('poster', {'track_inventory': False}),
        ):
            product = self.product(slug, **extra)
            self.assertNotIn('data-quick', self.cell(product))
            answer = self.client.post(_url(product), {'value': '9', 'was': ''})
            self.assertEqual(answer.status_code, 400, slug)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_the_bus_brings_the_column_and_a_visitor_changes_nothing(self):
        from plugins.registry import app_registry  # noqa: PLC0415

        product = self.product('axe', 5)
        self.assertEqual(self.client.get(_url(product)).status_code, 405)
        visitor = Client().post(_url(product), {'value': '9', 'was': '5'})
        self.assertIn(visitor.status_code, (302, 403))
        self.assertEqual(StockLevel.objects.get(variant__product=product).quantity, 5)
        app_registry._active.discard('inventory')
        self.addCleanup(app_registry._active.add, 'inventory')
        self.assertNotIn('data-col="stock"', self.client.get(LIST).content.decode())
