"""Live carrier rates at checkout: the buyer's address reaches the carrier."""

# ruff: noqa: PLC0415
from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.orders.models import Cart, CartItem
from plugins.installed.orders.services import OrderService
from plugins.installed.shipping.models import ShippingRate, ShippingZone
from plugins.installed.shipping.tests.test_labels import ORIGIN, _Answer

CHECKOUT = {'line1': 'Njegoseva 1', 'city': 'Podgorica', 'postal_code': '81000', 'country': 'ME'}


class LiveQuoteTestCase(TestCase):
    """One book in a cart, and one Shippo rate for Montenegro."""

    def setUp(self):
        from plugins.models import PluginConfig

        cache.clear()
        self.addCleanup(cache.clear)
        PluginConfig.objects.update_or_create(
            plugin_name='shipping',
            defaults={'config': {'shippo_api_key': 'k', 'shippo_default_address': ORIGIN}},
        )
        zone = ShippingZone.objects.create(name='Home', countries=['ME'])
        self.rate = ShippingRate.objects.create(
            zone=zone, name='Courier', computation='carrier_shippo'
        )
        book = Product.objects.create(
            name='Book',
            slug='b',
            sku='B',
            price=Money(10, 'EUR'),
            status='active',
            weight=Decimal('0.5'),
            length=20,
            width=13,
            height=2,
        )
        user = get_user_model().objects.create_user('buyer', 'buyer@x.test', 'pw')
        self.cart = Cart.objects.create(customer=user)
        CartItem.objects.create(cart=self.cart, product=book, quantity=1, unit_price=book.price)
        self.calls = []
        self.currency = 'EUR'
        self.price = '4.50'
        self.down = False

    def _post(self, url, **kwargs):
        self.calls.append(kwargs['json'])
        if self.down:
            raise OSError('no route')
        answer = _Answer({'rates': [{'amount': self.price, 'currency': self.currency}]})
        answer.raise_for_status = lambda: None
        return answer

    def _rates(self, address=CHECKOUT):
        from morpheus.core import MorpheusEvents, hook_registry

        with mock.patch('requests.post', self._post):
            return hook_registry.filter(
                MorpheusEvents.CHECKOUT_SHIPPING_RATES, None, cart=self.cart, address=address
            )


class LiveQuoteTests(LiveQuoteTestCase):
    def test_the_carrier_is_told_a_country_code_whoever_asks(self):
        from plugins.installed.orders.services import delivery_options
        from plugins.installed.shipping.services import list_available_rates

        address = {**CHECKOUT, 'country': 'Montenegro'}
        with mock.patch('requests.post', self._post):
            self.assertEqual(len(delivery_options(self.cart, address)), 1)
            cache.clear()
            rates = list_available_rates(cart=self.cart, country='Montenegro', address=address)
        self.assertEqual(len(rates), 1)
        self.assertEqual([sent['address_to']['country'] for sent in self.calls], ['ME', 'ME'])

    def test_checkout_offers_the_carriers_price(self):
        (option,) = self._rates()
        self.assertEqual((option['amount'], option['currency']), (Decimal('4.50'), 'EUR'))
        (sent,) = self.calls
        self.assertEqual(sent['address_to']['zip'], '81000')
        self.assertEqual(sent['address_to']['street1'], 'Njegoseva 1')
        self.assertEqual(sent['parcels'][0]['length'], '20')

    def test_the_order_charges_what_was_shown_without_asking_again(self):
        self._rates()
        with mock.patch('requests.post', self._post):
            breakdown = OrderService.calculate_cart_breakdown(
                cart=self.cart,
                address={**CHECKOUT, 'first_name': 'Ana', 'phone': '1'},
                shipping_rate_id=str(self.rate.pk),
            )
        self.assertEqual(breakdown['shipping'], Money(Decimal('4.50'), 'EUR'))
        self.assertEqual(breakdown['total'], Money(Decimal('14.50'), 'EUR'))
        self.assertEqual(len(self.calls), 1)

    def test_another_currency_is_converted_or_left_out(self):
        from core.models import ExchangeRate

        self.currency = 'USD'
        self.assertEqual(self._rates(), [])
        ExchangeRate.objects.create(base_currency='EUR', quote_currency='USD', rate=Decimal('1.25'))
        cache.clear()
        (option,) = self._rates()
        self.assertEqual((option['amount'], option['currency']), (Decimal('3.60'), 'EUR'))

    def test_no_postcode_asks_nobody(self):
        self.assertEqual(self._rates({'country': 'ME'}), [])
        self.assertEqual(self.calls, [])

    def test_the_merchants_own_price_stands_in_while_the_carrier_gives_none(self):
        self.rate.flat_amount = Money(7, 'EUR')
        self.rate.save()
        (option,) = self._rates({'country': 'ME'})
        self.assertEqual(option['amount'], Decimal('7'))
        (option,) = self._rates()
        self.assertEqual(option['amount'], Decimal('4.50'))

    def test_a_download_in_the_cart_adds_no_parcel(self):
        ebook = Product.objects.create(
            name='E',
            slug='e',
            sku='E',
            price=Money(5, 'EUR'),
            status='active',
            product_type='digital',
            requires_shipping=False,
            weight=9,
            length=90,
            width=90,
            height=90,
        )
        CartItem.objects.create(cart=self.cart, product=ebook, quantity=1, unit_price=ebook.price)
        self._rates()
        parcel = self.calls[0]['parcels'][0]
        self.assertEqual((parcel['weight'], parcel['length']), ('500', '20'))

    def test_a_carrier_that_is_down_is_not_asked_by_every_page(self):
        self.down = True
        self._rates()
        self._rates()
        self.assertEqual(len(self.calls), 1)
