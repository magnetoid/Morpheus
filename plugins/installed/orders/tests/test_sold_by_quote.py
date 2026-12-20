"""No cart or checkout takes a product sold by quote (v0.228.0)."""

from __future__ import annotations

from unittest import mock

from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.db import SessionStore
from django.test import RequestFactory, TestCase
from djmoney.money import Money

from core.hooks import MorpheusEvents, hook_registry
from core.quote_only import SoldByQuote
from plugins.installed.catalog.models import Product
from plugins.installed.orders.graphql.mutations import AddToCartInput, OrdersMutationExtension
from plugins.installed.orders.models import Cart, CartItem, Order
from plugins.installed.orders.services import CartService, OrderService

EVENT = MorpheusEvents.PRODUCT_SOLD_BY_QUOTE
US = {'first_name': 'Ana', 'line1': '1 Main St', 'city': 'Austin', 'country': 'US'}


class SoldByQuoteTests(TestCase):
    def setUp(self):
        self.chamber = Product.objects.create(
            name='Chamber', slug='chamber', sku='CH', status='active', price=Money(0, 'USD')
        )
        self.mug = Product.objects.create(
            name='Mug', slug='mug', sku='MUG', status='active', price=Money(10, 'USD')
        )
        saved = list(hook_registry._handlers.get(EVENT, []))
        self.addCleanup(lambda: hook_registry._handlers.__setitem__(EVENT, saved))
        hook_registry._handlers[EVENT] = []
        self.quoted = {str(self.chamber.pk)}
        hook_registry.register(
            EVENT, lambda value, product_id='', **_: value or product_id in self.quoted
        )

    def test_the_cart_refuses_it(self):
        cart = Cart.objects.create(session_key='a')
        with self.assertRaises(SoldByQuote) as caught:
            CartService.add_item(cart, str(self.chamber.pk))
        self.assertIn('Chamber', str(caught.exception))
        self.assertFalse(cart.items.exists())

    def test_the_cart_takes_anything_else(self):
        cart = Cart.objects.create(session_key='a')
        CartService.add_item(cart, str(self.mug.pk))
        self.assertEqual(cart.items.count(), 1)

    def test_a_line_from_before_it_was_marked_cannot_check_out(self):
        cart = Cart.objects.create(session_key='a')
        CartItem.objects.create(
            cart=cart, product=self.chamber, quantity=1, unit_price=Money(0, 'USD')
        )
        with self.assertRaises(SoldByQuote):
            OrderService.create_from_cart(cart, 'b@example.com', US, US)
        self.assertFalse(Order.objects.exists())

    def test_the_add_to_cart_mutation_says_why(self):
        session = SessionStore()
        session.create()
        request = RequestFactory().post('/graphql/')
        request.session = session
        request.user = AnonymousUser()
        info = mock.Mock()
        info.context = {'request': request}
        payload = OrdersMutationExtension().add_to_cart(
            info, AddToCartInput(product_id=str(self.chamber.pk), quantity=1)
        )
        self.assertEqual(payload.errors[0].code, 'SOLD_BY_QUOTE')
