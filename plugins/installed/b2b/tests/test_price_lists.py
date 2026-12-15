"""A company's price list sets what its people see and pay (R5, v0.222.0)."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.b2b.models import PriceList, PriceListItem
from plugins.installed.b2b.services_bulk_order import apply_to_cart
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.catalog.shopper_price import shopper_price
from plugins.installed.crm.models import Account
from plugins.installed.customers.models import Customer
from plugins.installed.orders.services import CartService
from plugins.registry import app_registry


def usd(amount) -> Money:
    return Money(Decimal(str(amount)), 'USD')


class PriceListTests(TestCase):
    def setUp(self):
        self.person = Customer.objects.create_user(
            email='buyer@acme.example', username='buyer', password='x'
        )
        self.account = Account.objects.create(name='Acme')
        self.account.customers.add(self.person)
        self.book = Product.objects.create(
            name='Atlas', slug='atlas', sku='AT', status='active', price=20
        )
        self.trade = self.price_list('Trade', self.account)

    def mode(self, value):
        plugin = app_registry.get('b2b')
        plugin.set_config('price_lists', value)
        self.addCleanup(plugin.invalidate_config_cache)

    def price_list(self, name, *accounts, **extra) -> PriceList:
        made = PriceList.objects.create(name=name, **extra)
        made.accounts.set(accounts)
        return made

    def row(self, price, *, variant=None, on=None, product=None):
        return PriceListItem.objects.create(
            price_list=on or self.trade,
            product=product or self.book,
            variant=variant,
            price=price if isinstance(price, Money) else usd(price),
        )

    def shown(self, variant=None, person=None):
        # A fresh customer, as each request loads one.
        customer = Customer.objects.get(pk=(person or self.person).pk)
        return shopper_price(self.book, variant=variant, customer=customer)

    def edition(self, sku, price) -> ProductVariant:
        return ProductVariant.objects.create(
            product=self.book, name=sku, sku=sku, price=usd(price) if price is not None else None
        )

    def test_off_by_default(self):
        self.row(12)
        self.assertEqual(self.shown(), usd(20))

    def test_the_companys_people_see_and_pay_the_list_price(self):
        self.mode('agreed')
        self.row(12)
        self.assertEqual(self.shown(), usd(12))
        line = CartService.add_item(
            CartService.get_or_create_cart(customer=self.person), str(self.book.pk)
        )
        self.assertEqual(line.unit_price, usd(12))

    def test_nobody_else_does(self):
        self.mode('agreed')
        self.row(12)
        other = Customer.objects.create_user(email='o@example.com', username='o', password='x')
        self.assertEqual(self.shown(person=other), usd(20))
        self.assertEqual(shopper_price(self.book), usd(20))

    def test_lowest_never_charges_more_than_the_shop(self):
        self.row(25)
        self.mode('lowest')
        self.assertEqual(self.shown(), usd(20))
        self.mode('agreed')
        self.assertEqual(self.shown(), usd(25))

    def test_an_editions_own_row_beats_the_products(self):
        self.mode('agreed')
        cloth, paper = self.edition('HC', 30), self.edition('PB', 20)
        self.row(15)
        self.row(22, variant=cloth)
        self.assertEqual(self.shown(cloth), usd(22))
        self.assertEqual(self.shown(paper), usd(15))

    def test_the_lowest_of_several_lists_wins(self):
        self.mode('agreed')
        self.row(15)
        self.row(14, on=self.price_list('Spring', self.account))
        self.assertEqual(self.shown(), usd(14))

    def test_the_default_list_serves_a_company_without_one(self):
        self.mode('agreed')
        self.row(11, on=self.price_list('Everyone', is_default=True))
        self.assertEqual(self.shown(), usd(20))  # Trade is theirs, and has no row
        self.trade.accounts.clear()
        self.assertEqual(self.shown(), usd(11))
        self.account.customers.clear()
        self.assertEqual(self.shown(), usd(20))  # not a company's person

    def test_a_zero_or_a_foreign_price_is_no_price(self):
        self.mode('agreed')
        row = self.row(0)
        self.assertEqual(self.shown(), usd(20))
        row.price = Money(Decimal('9'), 'EUR')
        row.save()
        self.assertEqual(self.shown(), usd(20))

    def test_a_copy_given_away_stays_free(self):
        self.mode('agreed')
        pdf = ProductVariant.objects.create(
            product=self.book, name='PDF', sku='PDF', price=usd(0), requires_shipping=False
        )
        self.row(12)
        self.assertEqual(self.shown(pdf), usd(0))

    def test_the_agreed_price_is_the_last_word(self):
        from plugins.installed.ai_assistant.models import DynamicPriceRule

        self.mode('agreed')
        ai = app_registry.get('ai_assistant')
        ai.set_config('enable_dynamic_pricing', True)
        self.addCleanup(ai.invalidate_config_cache)
        DynamicPriceRule.objects.create(product=self.book, multiplier=Decimal('1.15'))
        self.assertEqual(self.shown(), usd(23))
        self.row(12)
        self.assertEqual(self.shown(), usd(12))

    def test_the_bulk_reorder_charges_the_same_price(self):
        self.mode('agreed')
        self.row(12)
        cart = CartService.get_or_create_cart(customer=self.person)
        apply_to_cart(cart=cart, parsed_rows=[(1, 'AT', 2)])
        self.assertEqual(cart.items.get().unit_price, usd(12))

    def test_a_shelf_of_products_does_not_ask_for_the_lists_again(self):
        self.mode('agreed')
        self.row(12)
        customer = Customer.objects.get(pk=self.person.pk)
        shopper_price(self.book, customer=customer)
        edition = self.edition('PB', 20)
        with self.assertNumQueries(0):
            shopper_price(self.book, variant=edition, customer=customer)
