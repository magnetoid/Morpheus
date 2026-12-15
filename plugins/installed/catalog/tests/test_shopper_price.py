"""One function says what a shopper is shown for a product (R5, v0.222.0)."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from core.pricing import apply_price_filter
from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.catalog.shopper_price import shopper_price


def usd(amount) -> Money:
    return Money(Decimal(str(amount)), 'USD')


class ShopperPriceTests(TestCase):
    def rule(self, handler):
        hook_registry.register(MorpheusEvents.PRODUCT_CALCULATE_PRICE, handler, priority=10)
        self.addCleanup(hook_registry.unregister, MorpheusEvents.PRODUCT_CALCULATE_PRICE, handler)

    def book(self, **extra) -> Product:
        fields = {'name': 'Atlas', 'slug': 'atlas', 'sku': 'AT', 'status': 'active', 'price': 10}
        return Product.objects.create(**{**fields, **extra})

    def edition(self, book, sku, price) -> ProductVariant:
        return ProductVariant.objects.create(product=book, name=sku, sku=sku, price=usd(price))

    def test_the_filter_is_told_which_edition_it_prices(self):
        seen = []
        self.rule(lambda value, variant=None, **kw: seen.append(variant) or value)
        book = self.book()
        edition = self.edition(book, 'AT-1', 12)
        apply_price_filter(usd(12), product=book, variant=edition)
        self.assertEqual(seen, [edition])

    def test_the_customer_reaches_the_rule(self):
        self.rule(lambda value, customer=None, **kw: usd(7) if customer == 'buyer' else value)
        book = self.book()
        self.assertEqual(shopper_price(book, customer='buyer'), usd(7))
        self.assertEqual(shopper_price(book), usd(10))

    def test_from_price_is_the_cheapest_edition_after_the_rules(self):
        book = self.book(product_type='variable', price=0)
        self.edition(book, 'PB', 10)
        cloth = self.edition(book, 'HC', 30)
        self.rule(lambda value, variant=None, **kw: usd(8) if variant == cloth else value)
        self.assertEqual(shopper_price(book), usd(8))
        self.assertEqual(shopper_price(book, variant=cloth), usd(8))

    def test_a_free_download_is_not_the_from_price_while_another_edition_is_paid(self):
        book = self.book(product_type='variable', price=0)
        self.edition(book, 'PB', 10)
        ProductVariant.objects.create(
            product=book, name='PDF', sku='PDF', price=usd(0), requires_shipping=False
        )
        self.assertEqual(shopper_price(book), usd(10))

    def test_an_edition_without_a_price_costs_the_products_price(self):
        book = self.book()
        plain = ProductVariant.objects.create(product=book, name='PB', sku='PB', price=None)
        self.assertEqual(shopper_price(book, variant=plain), usd(10))
