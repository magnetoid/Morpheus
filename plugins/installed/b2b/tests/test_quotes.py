"""A quote becomes an order at the quoted amounts (R6, v0.223.0)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.utils import timezone
from djmoney.money import Money

from core.auth import verified
from plugins.installed.b2b import quotes
from plugins.installed.b2b.models import Quote
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.customers.models import Customer
from plugins.installed.orders.models import Order
from plugins.registry import app_registry

ADDRESS = {
    'first_name': 'Ana',
    'last_name': 'Buyer',
    'line1': 'Main 1',
    'city': 'Berlin',
    'postal_code': '10115',
}


def switch(case, **values):
    plugin = app_registry.get('b2b')
    for key, value in values.items():
        plugin.set_config(key, value)
    case.addCleanup(plugin.invalidate_config_cache)


class QuoteCase(TestCase):
    def setUp(self):
        switch(self, quotes_enabled=True)
        self.book = Product.objects.create(
            name='Atlas', slug='atlas', sku='AT', status='active', price=Money(20, 'USD')
        )
        self.buyer = Customer.objects.create_user(
            email='ana@acme.example', username='ana', password='x'
        )

    def sent(self, **details) -> Quote:
        quote = quotes.create_quote(company='Acme', email='ana@acme.example')
        quote = quotes.add_line(quote, sku='AT', price='15', quantity=2)
        quote = quotes.update(quote, **{'country': 'DE', 'shipping': '5', **details})
        return quotes.send(quote)

    def post(self, quote, **data):
        fields = {'answer': 'accept', 'version': quotes.version(quote), **ADDRESS, **data}
        return self.client.post(f'/quotes/{quote.token}/', fields)


class WritingTests(QuoteCase):
    def test_a_quote_adds_up(self):
        quote = self.sent(discount='3')
        self.assertEqual(quote.subtotal.amount, Decimal('30.00'))
        self.assertEqual(quote.total.amount, Decimal('32.00'))

    def test_the_tax_app_is_asked_for_where_it_goes(self):
        answer = {
            'tax': Money(6, 'USD'),
            'tax_lines': [{'label': 'VAT', 'amount': '6.00'}],
            'tax_included': [],
        }
        asked = {}

        def tax(event, value=None, **kwargs):
            if event == 'order.tax_quote':
                asked.update(kwargs)
                return answer
            return value

        with mock.patch('core.hooks.hook_registry.filter', side_effect=tax):
            quote = quotes.create_quote(email='ana@acme.example')
            quote = quotes.add_line(quote, description='Printing', price='30')
            quote = quotes.update(quote, country='DE')
        self.assertEqual(asked['address']['country'], 'DE')
        self.assertEqual(quote.total.amount, Decimal('36.00'))
        self.assertEqual(quote.tax_detail, {'tax_lines': [{'label': 'VAT', 'amount': '6.00'}]})

    def test_a_line_without_a_price_takes_the_shop_price(self):
        quote = quotes.add_line(quotes.create_quote(), sku='AT')
        self.assertEqual(quote.total.amount, Decimal('20.00'))

    def test_refusals(self):
        quote = quotes.create_quote()
        Product.objects.create(
            name='Tour', slug='tour', sku='TOUR', product_type='service', price=Money(9, 'USD')
        )
        series = Product.objects.create(
            name='Set', slug='set', sku='SET', product_type='variable', price=Money(0, 'USD')
        )
        ProductVariant.objects.create(product=series, name='A', sku='SET-A', price=Money(9, 'USD'))
        for line in (
            {'sku': 'NOPE'},
            {'sku': 'TOUR'},
            {'sku': 'SET'},
            {'description': 'No price'},
            {'sku': 'AT', 'quantity': 0},
            {'sku': 'AT', 'price': '-1'},
            {'sku': 'AT', 'price': 'NaN'},
            {},
        ):
            with self.subTest(line=line), self.assertRaises(quotes.QuoteError):
                quotes.add_line(quote, **line)
        for details in (
            {'email': 'nope'},
            {'country': 'Nowhere'},
            {'valid_until': 'soon'},
            {'discount': '1'},
        ):
            with self.subTest(details=details), self.assertRaises(quotes.QuoteError):
                quotes.update(quote, **details)

    def test_sending_needs_everything_the_order_needs(self):
        quote = quotes.create_quote()
        for step in (
            lambda q: quotes.add_line(q, sku='AT'),
            lambda q: quotes.update(q, email='ana@acme.example'),
            lambda q: quotes.update(q, country='DE'),
        ):
            with self.assertRaises(quotes.QuoteError):
                quotes.send(quote)
            quote = step(quote)
        quote = quotes.send(quote)
        self.assertEqual(quote.state, 'sent')
        self.assertEqual(quote.valid_until, timezone.localdate() + timedelta(days=30))
        self.assertIn(quotes.quote_url(quote), mail.outbox[-1].body)

    def test_a_sent_quote_is_locked_until_reopened(self):
        quote = self.sent()
        with self.assertRaises(quotes.QuoteError):
            quotes.add_line(quote, sku='AT')
        reopened = quotes.reopen(quote)
        quotes.add_line(reopened, sku='AT')
        self.assertContains(self.client.get(f'/quotes/{quote.token}/'), 'changing this quote')

    def test_off_means_off(self):
        quote = self.sent()
        switch(self, quotes_enabled=False)
        self.assertEqual(self.client.get(f'/quotes/{quote.token}/').status_code, 404)
        self.assertEqual(self.post(quote).status_code, 404)
        with self.assertRaises(quotes.QuoteError):
            quotes.send(quote)


class AcceptingTests(QuoteCase):
    def test_accepting_places_the_order_at_the_quoted_amounts(self):
        quote = self.sent(discount='3')
        page = self.client.get(f'/quotes/{quote.token}/')
        self.assertContains(page, 'Germany')
        self.assertIn('no-store', page['Cache-Control'])
        answer = self.post(quote)
        order = Order.objects.get()
        self.assertRedirects(answer, f'/pay/{order.public_token}/')
        self.assertEqual(order.total.amount, Decimal('32.00'))
        self.assertEqual(order.shipping_total.amount, Decimal('5.00'))
        self.assertEqual(order.source, 'quote')
        self.assertEqual(order.metadata['quote'], quote.quote_number)
        self.assertEqual(order.shipping_address['country'], 'DE')
        self.assertIn('pay_by', order.metadata)
        line = order.items.get()
        # A draft order lost the product of a line that names no edition.
        self.assertEqual((line.product, line.quantity), (self.book, 2))
        quote.refresh_from_db()
        self.assertEqual((quote.state, quote.converted_order), ('converted', order))

    def test_a_second_click_makes_no_second_order(self):
        quote = self.sent()
        first, second = self.post(quote), self.post(quote)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(first['Location'], second['Location'])

    def test_a_page_left_open_never_accepts_a_changed_quote(self):
        quote = self.sent()
        seen = quotes.version(quote)
        changed = quotes.send(quotes.add_line(quotes.reopen(quote), sku='AT'))
        answer = self.post(changed, version=seen)
        self.assertContains(answer, 'was changed')
        self.assertFalse(Order.objects.exists())

    def test_nor_other_lines_at_the_same_total(self):
        quote = self.sent()
        seen = quotes.version(quote)
        draft = quotes.reopen(quote)
        draft = quotes.remove_line(draft, draft.lines.get().pk)
        draft = quotes.add_line(draft, description='Something else', price='30')
        changed = quotes.send(draft)
        self.assertEqual(changed.total, quote.total)
        self.assertContains(self.post(changed, version=seen), 'was changed')
        self.assertFalse(Order.objects.exists())

    def test_emailing_it_again_keeps_an_open_page_valid(self):
        quote = self.sent()
        seen = quotes.version(quote)
        quotes.send(quote)
        self.post(quote, version=seen)
        self.assertEqual(Order.objects.count(), 1)

    def test_reading_the_page_changes_nothing(self):
        quote = self.sent()
        self.client.get(f'/quotes/{quote.token}/')
        quote.refresh_from_db()
        self.assertEqual(quote.state, 'sent')

    def test_an_expired_quote_is_refused(self):
        quote = self.sent()
        Quote.objects.update(valid_until=timezone.localdate() - timedelta(days=1))
        self.post(quote)
        self.assertFalse(Order.objects.exists())
        self.assertContains(self.client.get(f'/quotes/{quote.token}/'), 'has expired')
        quotes.expire_due()
        self.assertEqual(Quote.objects.get().state, 'expired')

    def test_declining(self):
        quote = self.sent()
        self.assertContains(self.post(quote, answer='decline'), 'You declined')
        self.post(quote)
        self.assertFalse(Order.objects.exists())

    def test_a_missing_address_is_asked_for(self):
        self.assertContains(self.post(self.sent(), line1=''), 'delivery address')
        self.assertFalse(Order.objects.exists())

    def test_the_buyer_cannot_move_the_delivery_country(self):
        self.post(self.sent(), country='US')
        self.assertEqual(Order.objects.get().shipping_address['country'], 'DE')

    def test_short_stock_changes_nothing(self):
        class InsufficientStockError(Exception):
            pass

        quote = self.sent()
        with mock.patch(
            'plugins.installed.orders.placement.place_order', side_effect=InsufficientStockError
        ):
            self.assertContains(self.post(quote), 'out of stock')
        quote.refresh_from_db()
        self.assertEqual(quote.state, 'sent')

    def test_an_account_that_never_confirmed_the_address_is_not_given_the_order(self):
        self.post(self.sent())
        self.assertIsNone(Order.objects.get().customer)

    def test_a_confirmed_account_gets_the_order(self):
        verified.record(self.buyer, self.buyer.email)
        self.post(self.sent())
        self.assertEqual(Order.objects.get().customer, self.buyer)

    def test_an_unknown_token_is_a_404(self):
        self.sent()
        for token in ('x', 'x' * 43):
            self.assertEqual(self.client.get(f'/quotes/{token}/').status_code, 404)
