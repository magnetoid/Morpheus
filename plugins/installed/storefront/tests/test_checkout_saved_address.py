"""The checkout knows a signed-in shopper's address, and keeps one when asked.

Until v0.238.3 the prefill sorted addresses by a column they do not have, the error was
swallowed, and the form came up empty; "Save this info for next time" was ticked in
every theme and nothing read it.
"""

from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.customers.models import Address, Customer

ROUTER = 'plugins.installed.payments.services.routing.create_payment_intent_for'
FORM = {
    'email': 'ana@example.com',
    'first_name': 'Ana',
    'last_name': 'Kovač',
    'address_line1': '1 Main Street',
    'city': 'Belgrade',
    'postal_code': '11000',
    'country': 'RS',
    'phone': '+381 11 000',
}


class _SignedIn(TestCase):
    def setUp(self):
        self.user = Customer.objects.create_user(
            username='ana', email='ana@example.com', password=None
        )
        self.client.force_login(self.user)
        product = Product.objects.create(
            name='Field Book', slug='field-book', sku='FIELD-1',
            price=Money(Decimal('12.00'), 'USD'), status='active',
        )  # fmt: skip
        self.client.post(f'/cart/add/{product.id}/', {'quantity': 1})

    def _order(self, **extra):
        with mock.patch(ROUTER, return_value={'success': True, 'client_secret': 'cs_x'}):
            response = self.client.post('/checkout/quick/', {**FORM, **extra})
        self.assertEqual(response.status_code, 302, response.content[:500])


class PrefillTests(_SignedIn):
    def test_the_form_starts_from_the_saved_address(self):
        Address.objects.create(
            customer=self.user, first_name='Ana', last_name='Kovač',
            address_line1='7 Old Road', city='Novi Sad', state='', postal_code='21000',
            country='RS',
        )  # fmt: skip
        body = self.client.get('/checkout/quick/').content.decode()
        self.assertIn('7 Old Road', body)
        self.assertIn('21000', body)


class SaveInfoTests(_SignedIn):
    def test_a_ticked_box_keeps_the_address(self):
        self._order(save_info='1')
        address = Address.objects.get(customer=self.user)
        self.assertEqual(
            (address.address_line1, address.city, address.postal_code, address.country),
            ('1 Main Street', 'Belgrade', '11000', 'RS'),
        )
        self.assertEqual(address.address_type, 'shipping')

    def test_the_same_address_is_kept_once(self):
        self._order(save_info='1')
        product = Product.objects.get()
        self.client.post(f'/cart/add/{product.id}/', {'quantity': 1})
        self._order(save_info='1')
        self.assertEqual(Address.objects.filter(customer=self.user).count(), 1)

    def test_a_billing_address_at_the_same_place_does_not_stand_in(self):
        Address.objects.create(
            customer=self.user, address_type='billing', first_name='Ana', last_name='Kovač',
            address_line1='1 Main Street', city='Belgrade', state='', postal_code='11000',
            country='RS',
        )  # fmt: skip
        self._order(save_info='1')
        self.assertEqual(
            sorted(
                Address.objects.filter(customer=self.user).values_list('address_type', flat=True)
            ),
            ['billing', 'shipping'],
        )

    def test_an_unticked_box_keeps_nothing(self):
        self._order()
        self.assertFalse(Address.objects.exists())


class GuestTests(TestCase):
    def test_a_guest_is_not_offered_the_box(self):
        product = Product.objects.create(
            name='Field Book', slug='field-book', sku='FIELD-1',
            price=Money(Decimal('12.00'), 'USD'), status='active',
        )  # fmt: skip
        self.client.post(f'/cart/add/{product.id}/', {'quantity': 1})
        self.assertNotIn('name="save_info"', self.client.get('/checkout/quick/').content.decode())
