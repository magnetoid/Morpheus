"""The cart and the order refuse a product where its rule forbids it (v0.205.0).

A line that ships is judged by its shipping country. A download is judged by the
address country, else the country the buyer stated, AND the country of the
connection (Cloudflare's CF-IPCountry); an API client's connection says nothing.
"""

from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory, TestCase
from djmoney.money import Money

from core import checkout_fields
from core.hooks import MorpheusEvents, hook_registry
from core.sale_countries import CountryNeeded, NotSoldInCountry, SaleRule
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.orders.editing import EditError, edit_order
from plugins.installed.orders.graphql.inputs import AddressInput
from plugins.installed.orders.graphql.mutations import (
    AddToCartInput,
    CompleteOrderInput,
    OrdersMutationExtension,
)
from plugins.installed.orders.models import Cart, CartItem, Order
from plugins.installed.orders.sale_countries import needs_stated_country
from plugins.installed.orders.services import CartService, OrderService

EVENT = MorpheusEvents.PRODUCT_SALE_COUNTRIES
ROUTER = 'plugins.installed.payments.services.routing.create_payment_intent_for'
US = {'first_name': 'Ana', 'line1': '1 Main St', 'city': 'Austin', 'country': 'US'}
DE = {'first_name': 'Ana', 'line1': 'Hauptstr. 1', 'city': 'Berlin', 'country': 'DE'}


def usd(amount) -> Money:
    return Money(Decimal(str(amount)), 'USD')


class _Restricted(TestCase):
    """A book sold only in the US, as a PDF and as a paperback, and a mug sold anywhere."""

    rule = SaleRule('only', frozenset({'US'}))

    def setUp(self):
        self.book = Product.objects.create(
            name='Styles', slug='styles', sku='STY', status='active', price=usd(9)
        )
        self.pdf = ProductVariant.objects.create(
            product=self.book, name='PDF', sku='STY-PDF', price=usd(5), requires_shipping=False
        )
        self.paperback = ProductVariant.objects.create(
            product=self.book, name='Paperback', sku='STY-PB', price=usd(12)
        )
        self.mug = Product.objects.create(
            name='Mug', slug='mug', sku='MUG', status='active', price=usd(10)
        )
        saved = list(hook_registry._handlers.get(EVENT, []))
        self.addCleanup(lambda: hook_registry._handlers.__setitem__(EVENT, saved))
        hook_registry._handlers[EVENT] = []
        restricted, rule = str(self.book.pk), self.rule

        def handler(value, product_id=None, **_):
            return rule if product_id == restricted else value

        hook_registry.register(EVENT, handler)

    def cart(self, *lines, key='sale-session'):
        cart = Cart.objects.create(session_key=key)
        for product, variant in lines:
            target = variant or product
            CartItem.objects.create(
                cart=cart, product=product, variant=variant, quantity=1, unit_price=target.price
            )
        return cart


class CartTests(_Restricted):
    def test_cart_refuses_pdf_from_germany(self):
        cart = Cart.objects.create(session_key='a')
        with self.assertRaises(NotSoldInCountry) as caught:
            CartService.add_item(
                cart, str(self.book.pk), variant_id=str(self.pdf.pk), connection_country='DE'
            )
        self.assertIn('Styles', str(caught.exception))
        self.assertIn('Germany', str(caught.exception))
        self.assertFalse(cart.items.exists())

    def test_cart_allows_paperback_from_germany(self):
        cart = Cart.objects.create(session_key='a')
        CartService.add_item(
            cart, str(self.book.pk), variant_id=str(self.paperback.pk), connection_country='DE'
        )
        self.assertEqual(cart.items.count(), 1)

    def test_cart_allows_pdf_without_cloudflare(self):
        cart = Cart.objects.create(session_key='a')
        CartService.add_item(cart, str(self.book.pk), variant_id=str(self.pdf.pk))
        self.assertEqual(cart.items.count(), 1)

    def test_add_to_cart_mutation_reads_the_connection(self):
        session = SessionStore()
        session.create()
        request = RequestFactory().post('/graphql/', HTTP_CF_IPCOUNTRY='DE')
        request.session = session
        request.user = AnonymousUser()
        info = mock.Mock()
        info.context = {'request': request}
        payload = OrdersMutationExtension().add_to_cart(
            info,
            AddToCartInput(product_id=str(self.book.pk), variant_id=str(self.pdf.pk), quantity=1),
        )
        self.assertEqual(payload.errors[0].code, 'NOT_SOLD_IN_COUNTRY')


class OrderTests(_Restricted):
    def test_order_refuses_pdf_stated_us_connection_de(self):
        cart = self.cart((self.book, self.pdf))
        with self.assertRaises(NotSoldInCountry):
            OrderService.create_from_cart(
                cart, 'b@example.com', {}, {},
                checkout_fields={'buyer_country': 'US'}, connection_country='DE',
            )  # fmt: skip
        self.assertFalse(Order.objects.exists())

    def test_order_allows_pdf_stated_us_connection_us(self):
        cart = self.cart((self.book, self.pdf))
        order = OrderService.create_from_cart(
            cart, 'b@example.com', {}, {},
            checkout_fields={'buyer_country': 'US'}, connection_country='US',
        )  # fmt: skip
        self.assertEqual(order.items.count(), 1)

    def test_mixed_cart_ships_to_us_from_germany(self):
        # The paperback goes to the US and may; the PDF is downloaded in Germany and may not.
        cart = self.cart((self.book, self.paperback), (self.book, self.pdf))
        with self.assertRaises(NotSoldInCountry) as caught:
            OrderService.create_from_cart(cart, 'b@example.com', US, US, connection_country='DE')
        self.assertEqual(caught.exception.country, 'DE')

        paperback_only = self.cart((self.book, self.paperback), key='other')
        order = OrderService.create_from_cart(
            paperback_only, 'b@example.com', US, US, connection_country='DE'
        )
        self.assertEqual(order.items.count(), 1)

    def test_paperback_shipped_to_germany_is_refused(self):
        cart = self.cart((self.book, self.paperback))
        with self.assertRaises(NotSoldInCountry):
            OrderService.create_from_cart(cart, 'b@example.com', DE, DE)

    def test_order_refuses_restricted_pdf_with_no_country(self):
        cart = self.cart((self.book, self.pdf))
        with self.assertRaises(CountryNeeded):
            OrderService.create_from_cart(cart, 'b@example.com', {}, {})

    def test_unrestricted_book_unchanged(self):
        cart = self.cart((self.mug, None))
        order = OrderService.create_from_cart(
            cart, 'b@example.com', DE, DE, connection_country='DE'
        )
        self.assertEqual(order.items.count(), 1)


class NowhereTests(_Restricted):
    rule = SaleRule('only', frozenset())

    def test_only_nowhere_refuses_everything(self):
        with self.assertRaises(NotSoldInCountry):
            OrderService.create_from_cart(
                self.cart((self.book, self.paperback)), 'b@example.com', US, US
            )
        with self.assertRaises(NotSoldInCountry):
            CartService.add_item(
                Cart.objects.create(session_key='x'),
                str(self.book.pk),
                variant_id=str(self.pdf.pk),
                connection_country='US',
            )


class CompleteOrderTests(_Restricted):
    def place(self, cart, *, address, stated='', verified=False, **headers):
        session = SessionStore()
        session.create()
        cart.session_key = session.session_key
        cart.save(update_fields=['session_key'])
        request = RequestFactory().post('/graphql/', **headers)
        request._morph_token_valid = verified
        request.session = session
        request.user = AnonymousUser()
        info = mock.Mock()
        info.context = {'request': request}
        inp = CompleteOrderInput(
            cart_id=str(cart.pk),
            email='buyer@example.com',
            shipping_address=AddressInput(**address),
            checkout_fields={'buyer_country': stated} if stated else None,
        )
        with mock.patch(ROUTER, return_value={'success': True, 'client_secret': 'cs_x'}):
            return OrdersMutationExtension().complete_order(info, inp)

    def test_complete_order_returns_not_sold_in_country(self):
        payload = self.place(
            self.cart((self.book, self.pdf)), address=US, stated='US', HTTP_CF_IPCOUNTRY='DE'
        )
        self.assertEqual(payload.errors[0].code, 'NOT_SOLD_IN_COUNTRY')
        self.assertEqual(payload.errors[0].message, '“Styles” is not sold in Germany.')
        self.assertFalse(Order.objects.exists())

    def test_bearer_order_ignores_connection(self):
        # An API client's server is not the shopper; a token nobody verified is no client.
        headers = {'HTTP_CF_IPCOUNTRY': 'DE', 'HTTP_AUTHORIZATION': 'Bearer abc'}
        fake = self.place(self.cart((self.book, self.pdf)), address=US, stated='US', **headers)
        self.assertEqual(fake.errors[0].code, 'NOT_SOLD_IN_COUNTRY')
        real = self.place(
            self.cart((self.book, self.pdf), key='real'),
            address=US,
            stated='US',
            verified=True,
            **headers,
        )
        self.assertEqual(real.errors, [])
        self.assertTrue(Order.objects.exists())


class EditOrderTests(_Restricted):
    def test_edit_order_refuses_added_book(self):
        order = OrderService.create_from_cart(self.cart((self.mug, None)), 'b@example.com', DE, DE)
        with self.assertRaises(EditError) as caught:
            edit_order(order, add=[{'sku': 'STY-PB', 'quantity': 1}])
        self.assertIn('not sold in Germany', str(caught.exception))
        self.assertEqual(order.items.count(), 1)

    def test_edit_order_adds_book_shipping_to_us(self):
        order = OrderService.create_from_cart(self.cart((self.mug, None)), 'b@example.com', US, US)
        edit_order(order, add=[{'sku': 'STY-PB', 'quantity': 1}])
        self.assertEqual(order.items.count(), 2)


class StatedCountryTests(_Restricted):
    """A download-only cart with a restricted book asks where the buyer lives."""

    def keys(self, cart):
        return [f['key'] for f in checkout_fields.fields(cart=cart)]

    def test_buyer_country_only_for_restricted_downloads(self):
        paperback = self.cart((self.book, self.paperback), key='pb')
        self.assertFalse(needs_stated_country(paperback))
        self.assertNotIn('buyer_country', self.keys(paperback))

        free_pdf = Product.objects.create(
            name='Free PDF', slug='free-pdf', sku='FREE', status='active', price=usd(3),
            requires_shipping=False,
        )  # fmt: skip
        unrestricted = self.cart((free_pdf, None), key='free')
        self.assertFalse(needs_stated_country(unrestricted))

        restricted = self.cart((self.book, self.pdf), key='pdf')
        self.assertTrue(needs_stated_country(restricted))
        (field,) = [
            f for f in checkout_fields.fields(cart=restricted) if f['key'] == 'buyer_country'
        ]
        self.assertTrue(field['required'])
        self.assertEqual(field['kind'], 'country')

        mixed = self.cart((self.book, self.pdf), (self.book, self.paperback), key='mixed')
        self.assertFalse(needs_stated_country(mixed))

    def test_the_field_defaults_to_the_connection(self):
        restricted = self.cart((self.book, self.pdf), key='pdf')
        request = RequestFactory().get('/checkout/', HTTP_CF_IPCOUNTRY='US')
        (field,) = [
            f
            for f in checkout_fields.fields(cart=restricted, request=request)
            if f['key'] == 'buyer_country'
        ]
        self.assertEqual(field['default'], 'US')

    def test_the_field_finds_the_cart_from_the_session(self):
        restricted = self.cart((self.book, self.pdf), key='pdf')
        request = RequestFactory().get('/checkout/')
        request.session = {'cart_id': str(restricted.pk)}
        self.assertIn('buyer_country', [f['key'] for f in checkout_fields.fields(request=request)])


class StatedCountryOrderTests(_Restricted):
    def order(self, stated, connection):
        session = SessionStore()
        session.create()
        cart = self.cart((self.book, self.pdf), key=session.session_key)
        request = RequestFactory().post('/graphql/', HTTP_CF_IPCOUNTRY=connection)
        request.session = session
        request.user = AnonymousUser()
        info = mock.Mock()
        info.context = {'request': request}
        inp = CompleteOrderInput(
            cart_id=str(cart.pk),
            email='buyer@example.com',
            shipping_address=AddressInput(first_name='Ana'),
            checkout_fields={'buyer_country': stated} if stated else None,
        )
        with mock.patch(ROUTER, return_value={'success': True, 'client_secret': 'cs_x'}):
            return OrdersMutationExtension().complete_order(info, inp)

    def test_order_uses_stated_country(self):
        self.assertEqual(self.order('US', 'US').errors, [])
        refused = self.order('DE', 'US')
        self.assertEqual(refused.errors[0].code, 'NOT_SOLD_IN_COUNTRY')
        self.assertIn('Germany', refused.errors[0].message)

    def test_a_missing_stated_country_is_a_missing_answer(self):
        payload = self.order('', 'US')
        self.assertEqual(payload.errors[0].code, 'CHECKOUT_FIELDS')
        self.assertEqual(Order.objects.count(), 0)


class EverywhereTests(_Restricted):
    """A book the merchant cleared for every country asks for none."""

    rule = SaleRule('everywhere', frozenset())

    def test_everywhere_download_needs_no_country(self):
        cart = self.cart((self.book, self.pdf))
        self.assertFalse(needs_stated_country(cart))
        order = OrderService.create_from_cart(cart, 'b@example.com', {}, {})
        self.assertEqual(order.items.count(), 1)


class OtherDoorTests(_Restricted):
    def test_a_variant_belongs_to_its_product(self):
        with self.assertRaises(ValueError):
            CartService.add_item(
                Cart.objects.create(session_key='v'), str(self.mug.pk), variant_id=str(self.pdf.pk)
            )

    def test_a_restricted_gift_is_left_out(self):
        def gift(value, **_):
            value.setdefault('meta', {})['gift_lines'] = [
                {'product_id': str(self.book.pk), 'variant_id': str(self.paperback.pk)}
            ]
            return value

        event = MorpheusEvents.CART_CALCULATE_BREAKDOWN
        hook_registry.register(event, gift, priority=99)
        self.addCleanup(hook_registry.unregister, event, gift)
        for address, lines in ((DE, 1), (US, 2)):
            cart = self.cart((self.mug, None), key=address['country'])
            order = OrderService.create_from_cart(cart, 'b@example.com', address, address)
            self.assertEqual(order.items.count(), lines, address['country'])
