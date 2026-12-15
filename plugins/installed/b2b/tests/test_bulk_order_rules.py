"""The bulk reorder obeys the cart's own rules: it adds through ``CartService.add_item``."""

from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.b2b.services_bulk_order import apply_to_cart
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.customers.models import Customer
from plugins.installed.inventory.cart_reservations import ReservationResult
from plugins.installed.orders.models import Cart


class BulkOrderRuleTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create_user(
            email='buyer@rules.example', username='rules-buyer', password='x'
        )
        self.cart = Cart.objects.create(customer=self.customer)

    def product(self, sku, **extra):
        fields = {'name': sku, 'slug': sku.lower(), 'status': 'active'}
        fields['price'] = Money(Decimal('10'), extra.pop('currency', 'USD'))
        return Product.objects.create(sku=sku, **{**fields, **extra})

    def add(self, *rows):
        return apply_to_cart(
            cart=self.cart, parsed_rows=[(n, *row) for n, row in enumerate(rows, 1)]
        )

    def reasons(self, result):
        return {f['sku']: f['reason'] for f in result.lines_failed}

    def test_an_edition_out_of_stock_is_refused_and_the_rest_is_added(self):
        atlas = self.product('ATLAS', product_type='variable')
        edition = ProductVariant.objects.create(
            product=atlas, name='Hardback', sku='ATLAS-HC', price=Money(30, 'USD')
        )
        self.product('PLAIN')
        # The hold itself lives in Redis, which tests do without.
        short = ReservationResult(ok=False, held=0, available=2, reason='insufficient')
        with mock.patch(
            'plugins.installed.inventory.cart_reservations.reserve', return_value=short
        ) as hold:
            result = self.add(('ATLAS-HC', 5), ('PLAIN', 1))
        self.assertEqual(hold.call_args.kwargs['variant_id'], str(edition.pk))
        self.assertEqual(result.lines_added, 1)
        self.assertIn('2 left in stock', self.reasons(result)['ATLAS-HC'])
        self.assertEqual([i.product.sku for i in self.cart.items.all()], ['PLAIN'])

    def test_one_cart_holds_one_currency(self):
        self.product('DOLLAR')
        self.product('EURO', currency='EUR')
        result = self.add(('DOLLAR', 1), ('EURO', 1))
        self.assertIn('one currency', self.reasons(result)['EURO'])

    def test_what_is_not_for_sale_is_refused(self):
        self.product('UNPRICED', price=Money(0, 'USD'))
        self.product('TOUR', product_type='service')
        atlas = self.product('ATLAS', product_type='variable')
        ProductVariant.objects.create(
            product=atlas, name='Old', sku='ATLAS-OLD', price=Money(5, 'USD'), is_active=False
        )
        result = self.add(('UNPRICED', 1), ('TOUR', 1), ('ATLAS-OLD', 1))
        self.assertEqual(result.lines_added, 0)
        self.assertEqual(set(self.reasons(result)), {'UNPRICED', 'TOUR', 'ATLAS-OLD'})

    def test_a_product_with_editions_asks_for_the_edition(self):
        atlas = self.product('ATLAS', product_type='variable')
        ProductVariant.objects.create(
            product=atlas, name='Hardback', sku='ATLAS-HC', price=Money(30, 'USD')
        )
        self.assertIn('edition', self.reasons(self.add(('ATLAS', 1)))['ATLAS'])

    def test_an_absurd_quantity_is_refused(self):
        self.product('PLAIN')
        self.assertIn('PLAIN', self.reasons(self.add(('PLAIN', 10**12))))

    def test_a_refusal_names_its_row(self):
        self.product('PLAIN')
        result = self.add(('PLAIN', 1), ('NOPE', 1))
        self.assertEqual([f['row'] for f in result.lines_failed], [2])

    def test_the_connection_country_reaches_the_cart(self):
        self.product('PLAIN')
        with mock.patch(
            'plugins.installed.orders.services.CartService.add_item',
            side_effect=ValueError('not sold there'),
        ) as add:
            apply_to_cart(cart=self.cart, parsed_rows=[(1, 'PLAIN', 1)], connection_country='DE')
        self.assertEqual(add.call_args.kwargs['connection_country'], 'DE')
