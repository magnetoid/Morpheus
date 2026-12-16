"""A live rate is charged only at a price the shopper saw, and never becomes free."""

# ruff: noqa: PLC0415
from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from djmoney.money import Money

from plugins.installed.orders.models import Order
from plugins.installed.orders.services import OrderService
from plugins.installed.shipping.tests.test_live_quotes import CHECKOUT, LiveQuoteTestCase

FORM = {
    'email': 'buyer@x.test',
    'first_name': 'Ana',
    'last_name': 'B',
    'address_line1': 'Njegoseva 1',
    'city': 'Podgorica',
    'postal_code': '81000',
    'country': 'ME',
}


class UnpricedRateTests(LiveQuoteTestCase):
    def test_a_live_rate_without_a_price_is_no_free_delivery(self):
        self.assertEqual(self._rates({'country': 'ME'}), [])

    def test_a_zone_without_live_rates_keeps_the_free_standard_delivery(self):
        self.rate.delete()
        self.assertIsNone(self._rates())

    def _order(self, rate_id):
        self.cart.metadata = {'shipping_rate_id': rate_id}
        self.cart.save()
        with mock.patch('requests.post', self._post):
            return OrderService.create_from_cart(
                cart=self.cart,
                email='buyer@x.test',
                shipping_address=dict(CHECKOUT),
                billing_address=dict(CHECKOUT),
            )

    def test_an_order_is_refused_when_its_rate_has_no_price(self):
        self.down = True
        with self.assertRaisesMessage(ValueError, 'delivery option'):
            self._order(str(self.rate.pk))
        self.assertEqual(Order.objects.count(), 0)

    def test_an_order_is_placed_at_the_quoted_price(self):
        self.assertEqual(
            self._order(str(self.rate.pk)).shipping_total, Money(Decimal('4.50'), 'EUR')
        )

    def test_a_rate_for_one_state_is_charged_as_offered(self):
        zone = self.rate.zone
        zone.countries, zone.regions = ['US'], ['CA']
        zone.save()
        self.rate.computation, self.rate.flat_amount = 'flat', Money(6, 'EUR')
        self.rate.save()
        address = {'country': 'US', 'state': 'CA', 'postal_code': '90001'}
        self.assertEqual(self._rates(address)[0]['amount'], Decimal('6'))
        breakdown = OrderService.calculate_cart_breakdown(
            cart=self.cart, address=address, shipping_rate_id=str(self.rate.pk)
        )
        self.assertEqual(breakdown['shipping'], Money(6, 'EUR'))

    def test_the_standard_choice_still_places_an_order(self):
        self.rate.delete()
        self.assertEqual(self._order('standard').shipping_total.amount, 0)


class CarrierCallTests(LiveQuoteTestCase):
    def test_a_fixed_rate_asks_no_carrier(self):
        from plugins.installed.shipping.models import ShippingRate
        from plugins.installed.shipping.services import quote_rate

        flat = ShippingRate.objects.create(
            zone=self.rate.zone, name='Post', computation='flat', flat_amount=Money(3, 'EUR')
        )
        with mock.patch('requests.post', self._post):
            quote = quote_rate(
                cart=self.cart, rate_id=str(flat.pk), country='ME', address=dict(CHECKOUT)
            )
        self.assertEqual(quote['amount'], Money(3, 'EUR'))
        self.assertEqual(self.calls, [])

    def test_a_carrier_that_is_down_is_left_alone_for_every_buyer(self):
        self.down = True
        self._rates()
        self._rates({**CHECKOUT, 'postal_code': '85330'})
        self.assertEqual(len(self.calls), 1)

    def test_the_wallets_short_address_and_the_full_one_find_one_price(self):
        self._rates({'city': 'Podgorica', 'postal_code': '81000', 'country': 'ME'})
        self._rates()
        self.assertEqual(len(self.calls), 1)

    def test_a_redacted_british_postcode_finds_the_same_price(self):
        self.rate.zone.countries = ['GB']
        self.rate.zone.save()
        place = {'city': 'London', 'country': 'GB'}
        self._rates({**place, 'postal_code': 'SW1A'})
        self._rates({**place, 'postal_code': 'SW1A 2AA'})
        self._rates({**place, 'postal_code': 'N1 9GU'})
        self.assertEqual(len(self.calls), 2)


class ShownPriceTests(LiveQuoteTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.cart.customer)
        session = self.client.session
        session['cart_id'] = str(self.cart.pk)
        session.save()
        self.price = '14.90'

    def _send(self, url, data):
        with mock.patch('requests.post', self._post):
            return self.client.post(url, data)

    def test_one_page_shows_the_price_before_it_places_the_order(self):
        data = {**FORM, 'payment_method': 'manual'}
        page = self._send('/checkout/quick/', data)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '14.90')
        self.assertEqual(Order.objects.count(), 0)
        self._send('/checkout/quick/', {**data, 'shipping_rate_id': str(self.rate.pk)})
        self.assertEqual(Order.objects.get().shipping_total.amount, Decimal('14.90'))

    def test_one_page_refuses_an_address_nobody_prices(self):
        self.down = True
        page = self._send('/checkout/quick/', {**FORM, 'payment_method': 'manual'})
        self.assertContains(page, 'deliver')
        self.assertEqual(Order.objects.count(), 0)

    def _to_review(self):
        session = self.client.session
        session['checkout_address'] = dict(FORM)
        session.save()
        self._send('/checkout/shipping/', {'shipping_rate_id': str(self.rate.pk)})

    def test_review_says_when_the_price_moved(self):
        self._to_review()
        cache.clear()
        self.price = '19.90'
        page = self._send('/checkout/review/', {})
        self.assertContains(page, '19.90')
        self.assertEqual(Order.objects.count(), 0)
        self._send('/checkout/review/', {})
        self.assertEqual(Order.objects.get().shipping_total.amount, Decimal('19.90'))

    def test_review_says_when_the_choice_is_gone(self):
        self._to_review()
        cache.clear()
        self.down = True
        self.assertContains(self._send('/checkout/review/', {}), 'no longer available')
        self.assertEqual(Order.objects.count(), 0)
