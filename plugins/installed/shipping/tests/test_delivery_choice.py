"""An order that ships names a delivery choice the store prices for its address."""

# ruff: noqa: PLC0415
from __future__ import annotations

import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.orders.models import Cart, CartItem, Order
from plugins.installed.shipping.models import ShippingRate, ShippingZone

COMPLETE = """
mutation C($input: CompleteOrderInput!) {
  completeOrder(input: $input) { orderNumber errors { code message } }
}
"""
TOTALS = """
query T($cartId: ID!, $address: AddressInput, $rate: String) {
  cartTotals(cartId: $cartId, address: $address, shippingRateId: $rate) { shipping { amount } }
}
"""
RATES = """
query R($cartId: ID!, $address: AddressInput!) {
  shippingRates(cartId: $cartId, address: $address) { rateId }
}
"""
GERMANY = {'line1': 'Weg 1', 'city': 'Berlin', 'postalCode': '10115', 'country': 'DE'}


class DeliveryChoiceTests(TestCase):
    def setUp(self):
        self.zone = ShippingZone.objects.create(name='Germany', countries=['DE', 'GB'])
        self.rate = ShippingRate.objects.create(
            zone=self.zone, name='Post', computation='flat', flat_amount=Money(5, 'EUR')
        )
        self.book = Product.objects.create(
            name='Book', slug='b', sku='B', price=Money(10, 'EUR'), status='active'
        )
        user = get_user_model().objects.create_user('buyer', 'buyer@x.test', 'pw')
        self.cart = Cart.objects.create(customer=user)
        CartItem.objects.create(
            cart=self.cart, product=self.book, quantity=1, unit_price=self.book.price
        )
        self.client.force_login(user)

    def _ask(self, query, variables):
        answer = self.client.post(
            '/graphql/',
            json.dumps({'query': query, 'variables': variables}),
            content_type='application/json',
        ).json()
        self.assertNotIn('errors', answer)
        return answer['data']

    def _order(self, rate=None, address=GERMANY):
        return self._ask(
            COMPLETE,
            {
                'input': {
                    'cartId': str(self.cart.pk),
                    'email': 'buyer@x.test',
                    'shippingAddress': address,
                    'shippingRateId': rate,
                    'paymentGateway': 'manual',
                }
            },
        )['completeOrder']

    def _refused(self, answer):
        self.assertEqual([e['code'] for e in answer['errors']], ['DELIVERY_CHOICE'])
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(self.cart.items.count(), 1)

    def test_an_order_without_a_choice_is_refused_where_there_are_rates(self):
        self._refused(self._order())

    def test_the_free_words_are_no_choice_where_there_are_rates(self):
        for word in ('standard', 'no-shipping', 'made-up'):
            with self.subTest(word):
                self._refused(self._order(word))

    def test_a_refused_order_can_be_sent_again_with_a_choice(self):
        self._refused(self._order('standard'))
        self.assertEqual(self._order(str(self.rate.pk))['errors'], [])
        self.assertEqual(Order.objects.get().shipping_total, Money(Decimal('5'), 'EUR'))

    def test_a_country_nobody_can_read_is_refused(self):
        for country in ('', 'Somewhere', 'XX'):
            with self.subTest(country):
                self._refused(self._order(address={**GERMANY, 'country': country}))

    def test_a_country_written_out_is_read_everywhere(self):
        address = {**GERMANY, 'country': 'United Kingdom'}
        where = {'cartId': str(self.cart.pk), 'address': address}
        rate = str(self.rate.pk)
        self.assertEqual(self._ask(RATES, where)['shippingRates'], [{'rateId': rate}])
        totals = self._ask(TOTALS, {**where, 'rate': rate})['cartTotals']
        self.assertEqual(Decimal(totals['shipping']['amount']), 5)
        self.assertEqual(self._order(rate, address)['errors'], [])
        order = Order.objects.get()
        self.assertEqual(order.shipping_total.amount, 5)
        self.assertEqual(order.shipping_address['country'], 'GB')

    def test_a_store_without_rates_still_delivers_free(self):
        self.rate.delete()
        self.assertEqual(self._order(address={**GERMANY, 'country': ''})['errors'], [])
        self.assertEqual(Order.objects.get().shipping_total.amount, 0)

    def test_a_country_no_zone_covers_keeps_the_stores_standard_delivery(self):
        self.assertEqual(self._order(address={**GERMANY, 'country': 'FR'})['errors'], [])

    def test_a_download_needs_no_choice(self):
        Product.objects.filter(pk=self.book.pk).update(requires_shipping=False)
        # Cash on delivery takes no download, so this one is free.
        self.cart.items.update(unit_price=Money(0, 'EUR'))
        self.assertEqual(self._order()['errors'], [])
