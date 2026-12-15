"""The cart charges the price the customer is shown, also after signing in (R5)."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from django.test import TestCase
from djmoney.money import Money

from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.customers.models import Customer
from plugins.installed.orders.models import Cart
from plugins.installed.orders.services import CartService, merge_session_cart_on_login


def usd(amount) -> Money:
    return Money(Decimal(str(amount)), 'USD')


class CustomerPriceCartTests(TestCase):
    def setUp(self):
        self.buyer = Customer.objects.create_user(
            email='buyer@example.com', username='buyer', password='x'
        )
        self.book = Product.objects.create(
            name='Atlas', slug='atlas', sku='AT', status='active', price=10
        )
        self.seen = []

        def rule(value, customer=None, variant=None, **kw):
            self.seen.append(variant)
            return usd(7) if customer is not None and customer.pk == self.buyer.pk else value

        hook_registry.register(MorpheusEvents.PRODUCT_CALCULATE_PRICE, rule, priority=10)
        self.addCleanup(hook_registry.unregister, MorpheusEvents.PRODUCT_CALCULATE_PRICE, rule)

    def sign_in(self):
        request = SimpleNamespace(session=SimpleNamespace(session_key='guest'))
        merge_session_cart_on_login(request, self.buyer)
        return Cart.objects.get(customer=self.buyer)

    def guest_cart(self):
        cart = CartService.get_or_create_cart(session_key='guest')
        return cart, CartService.add_item(cart, str(self.book.pk))

    def test_the_edition_reaches_the_rule(self):
        edition = ProductVariant.objects.create(
            product=self.book, name='PB', sku='PB', price=usd(10)
        )
        cart = CartService.get_or_create_cart(customer=self.buyer)
        CartService.add_item(cart, str(self.book.pk), variant_id=str(edition.pk))
        self.assertEqual(self.seen, [edition])

    def test_signing_in_gives_a_guests_cart_the_customers_price(self):
        _cart, line = self.guest_cart()
        self.assertEqual(line.unit_price, usd(10))
        self.assertEqual(self.sign_in().items.get().unit_price, usd(7))

    def test_signing_in_to_an_account_with_a_cart_does_too(self):
        other = Product.objects.create(name='B', slug='b', sku='B', status='active', price=20)
        CartService.add_item(
            CartService.get_or_create_cart(customer=self.buyer), str(other.pk), quantity=1
        )
        self.guest_cart()
        cart = self.sign_in()
        self.assertEqual(cart.items.get(product=self.book).unit_price, usd(7))

    def test_a_line_with_another_price_is_left_alone(self):
        _cart, line = self.guest_cart()
        line.unit_price = usd(9)
        line.save(update_fields=['unit_price'])
        self.assertEqual(self.sign_in().items.get().unit_price, usd(9))
