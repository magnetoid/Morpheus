"""The quote form as a dialog (v0.230.0).

The app's `form_display` setting says where the form is: under the price (`inline`), in
one dialog every page carries (`dialog`), or whichever the active theme asks for
(`theme`, the default; a theme that says nothing keeps it inline). In dialog mode the
product page shows a button, the dialog lets the visitor pick the product, and the same
form is a page of its own for a browser without scripts.
"""

from __future__ import annotations

from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.quote_requests import display
from plugins.installed.quote_requests.selling import mark, quote_products
from plugins.registry import app_registry


def _chamber(slug='oxy-chamber', **fields):
    fields.setdefault('status', 'active')
    return Product.objects.create(
        name=fields.pop('name', 'Oxy chamber'), slug=slug, sku=slug, price=Money(0, 'USD'), **fields
    )


class DisplayModeTests(TestCase):
    def setUp(self):
        plugin = app_registry.get('quote_requests')
        self.addCleanup(plugin.invalidate_config_cache)
        self.plugin = plugin

    def test_a_theme_that_says_nothing_keeps_the_form_inline(self):
        self.assertEqual(display.mode(), 'inline')

    def test_the_theme_decides_until_the_merchant_does(self):
        with mock.patch.object(display, '_theme_asks', return_value='dialog'):
            self.assertEqual(display.mode(), 'dialog')
            with mock.patch.object(self.plugin, 'get_config_value', return_value='inline'):
                self.assertEqual(display.mode(), 'inline')

    def test_the_merchant_can_ask_for_the_dialog_on_any_theme(self):
        with mock.patch.object(self.plugin, 'get_config_value', return_value='dialog'):
            self.assertEqual(display.mode(), 'dialog')

    def test_an_unknown_value_is_inline(self):
        with mock.patch.object(self.plugin, 'get_config_value', return_value='popup'):
            self.assertEqual(display.mode(), 'inline')


class QuoteProductsTests(TestCase):
    def test_only_live_goods_sold_by_quote_are_offered(self):
        marked = _chamber()
        mark(marked, True)
        _chamber('priced', name='Priced')  # not marked
        mark(_chamber('draft', name='Draft', status='draft'), True)
        mark(_chamber('course', name='Course', product_type='service'), True)
        self.assertEqual(quote_products(), [(str(marked.pk), 'Oxy chamber')])

    def test_a_long_catalogue_still_offers_the_product_on_screen(self):
        first = _chamber('a-first', name='A first')
        last = _chamber('z-last', name='Z last')
        mark(first, True)
        mark(last, True)
        self.assertEqual(quote_products(limit=1), [(str(first.pk), 'A first')])
        self.assertEqual(
            quote_products(limit=1, include=str(last.pk)),
            [(str(last.pk), 'Z last'), (str(first.pk), 'A first')],
        )
        self.assertEqual(len(quote_products(limit=1, include='not-an-id')), 1)

    def test_a_product_not_sold_by_quote_is_never_added(self):
        priced = _chamber('priced', name='Priced')
        self.assertEqual(quote_products(include=str(priced.pk)), [])


class DialogPagesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.chamber = _chamber()
        mark(self.chamber, True)
        patcher = mock.patch.object(display, 'mode', return_value='dialog')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_product_page_shows_a_button_and_the_dialog(self):
        html = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('data-quote-open', html)
        self.assertIn(f'data-quote-product="{self.chamber.pk}"', html)
        self.assertEqual(html.count('<dialog id="quote-dialog"'), 1)
        self.assertEqual(
            html.count('action="/quote-request/"'), 1
        )  # the form is in the dialog only
        self.assertIn(f'<option value="{self.chamber.pk}" selected>Oxy chamber</option>', html)

    def test_every_page_carries_the_dialog(self):
        html = self.client.get('/').content.decode()
        self.assertEqual(html.count('<dialog id="quote-dialog"'), 1)
        self.assertIn(f'<option value="{self.chamber.pk}">Oxy chamber</option>', html)

    def test_no_dialog_while_nothing_is_sold_by_quote(self):
        mark(self.chamber, False)
        self.assertNotIn('quote-dialog', self.client.get('/').content.decode())

    def test_the_form_is_a_page_of_its_own_too(self):
        response = self.client.get('/quote-request/', {'product': str(self.chamber.pk)})
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn(f'<option value="{self.chamber.pk}" selected>Oxy chamber</option>', html)
        self.assertIn('noindex', html)

    def test_the_page_is_not_found_while_nothing_is_sold_by_quote(self):
        mark(self.chamber, False)
        self.assertEqual(self.client.get('/quote-request/').status_code, 404)


class InlinePagesTests(TestCase):
    def test_the_form_stays_under_the_price_and_no_dialog_is_added(self):
        chamber = _chamber()
        mark(chamber, True)
        html = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('id="quote-request"', html)
        self.assertNotIn('quote-dialog', html)
        self.assertNotIn('quote-dialog', self.client.get('/').content.decode())
