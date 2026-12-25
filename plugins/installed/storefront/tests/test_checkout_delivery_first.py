"""The one-page checkout shows delivery and the full total before the button
(v0.239.0): for the address it starts from, and again whenever the address
changes, so the first press places the order."""

from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.customers.models import Address, Customer
from plugins.installed.orders.models import Order
from plugins.installed.shipping.models import ShippingRate, ShippingZone

ROUTER = 'plugins.installed.payments.services.routing.create_payment_intent_for'
FORM = {
    'email': 'ana@example.com',
    'first_name': 'Ana',
    'last_name': 'Kovač',
    'address_line1': '7 Old Road',
    'city': 'Novi Sad',
    'postal_code': '21000',
    'country': 'RS',
}


class DeliveryFirstTests(TestCase):
    def setUp(self):
        self.user = Customer.objects.create_user(
            username='ana', email='ana@example.com', password=None
        )
        self.client.force_login(self.user)
        Address.objects.create(
            customer=self.user, first_name='Ana', last_name='Kovač',
            address_line1='7 Old Road', city='Novi Sad', state='', postal_code='21000',
            country='RS',
        )  # fmt: skip
        home = ShippingZone.objects.create(name='Serbia', countries=['RS'])
        ShippingRate.objects.create(
            zone=home, name='Serbian Post', computation='flat', flat_amount=Money(5, 'USD')
        )
        abroad = ShippingZone.objects.create(name='Germany', countries=['DE'])
        ShippingRate.objects.create(
            zone=abroad, name='Air parcel', computation='flat', flat_amount=Money(9, 'USD')
        )
        product = Product.objects.create(
            name='Field Book', slug='field-book', sku='FIELD-1',
            price=Money(Decimal('12.00'), 'USD'), status='active',
        )  # fmt: skip
        self.client.post(f'/cart/add/{product.id}/', {'quantity': 1})

    def _post(self, **extra):
        with mock.patch(ROUTER, return_value={'success': True, 'client_secret': 'cs_x'}):
            return self.client.post('/checkout/quick/', {**FORM, **extra})

    def test_the_first_view_shows_delivery_for_the_saved_address(self):
        body = self.client.get('/checkout/quick/').content.decode()
        self.assertIn('Serbian Post', body)
        self.assertNotIn('Air parcel', body)

    def test_the_first_view_totals_include_that_delivery(self):
        body = self.client.get('/checkout/quick/').content.decode()
        self.assertIn('17.00', body)

    def test_the_first_press_places_the_order(self):
        self.client.get('/checkout/quick/')
        response = self._post()
        self.assertEqual(response.status_code, 302, response.content[:300])
        self.assertEqual(Order.objects.get().shipping_total, Money(5, 'USD'))

    def test_a_changed_address_is_priced_without_placing_an_order(self):
        self.client.get('/checkout/quick/')
        response = self._post(country='DE', quote='1')
        self.assertEqual(response.status_code, 200)
        body = response.content.decode()
        self.assertIn('Air parcel', body)
        self.assertIn('21.00', body)
        self.assertEqual(Order.objects.count(), 0)

    def test_after_that_the_first_press_places_the_order_at_the_new_price(self):
        self.client.get('/checkout/quick/')
        self._post(country='DE', quote='1')
        response = self._post(country='DE')
        self.assertEqual(response.status_code, 302, response.content[:300])
        self.assertEqual(Order.objects.get().shipping_total, Money(9, 'USD'))

    def test_a_price_never_shown_is_still_shown_first(self):
        # No page was opened for Germany: the order waits, as before.
        self.client.get('/checkout/quick/')
        response = self._post(country='DE')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)

    def test_pricing_a_half_typed_address_shows_no_error(self):
        response = self._post(country='DE', address_line1='', city='', quote='1')
        body = response.content.decode()
        self.assertNotIn('Please fill in', body)
        self.assertNotIn('data-error-fields="address_line1 city"', body)
        self.assertEqual(Order.objects.count(), 0)

    def test_a_refused_form_names_its_fields(self):
        response = self._post(address_line1='', city='')
        self.assertIn('data-error-fields="address_line1 city"', response.content.decode())
