"""What the shopper sees of where a book may be sold (v0.205.0): a line under the
price, the same for every visitor, and a private check of the visitor's own country
that disables the cart button for a download that may not be sold there."""

from __future__ import annotations

import re
from decimal import Decimal

from django.test import TestCase, override_settings
from djmoney.money import Money

from plugins.installed.book_product.tests.test_sale_rules import make_book
from plugins.installed.catalog.models import ProductVariant
from themes.registry import theme_registry

MARKER = 'data-book-sale-countries'


def _variants(book):
    product = book.product
    pdf = ProductVariant.objects.create(
        product=product, name='PDF', sku=f'{product.sku}-PDF',
        price=Money(Decimal('5'), 'USD'), requires_shipping=False,
    )  # fmt: skip
    paperback = ProductVariant.objects.create(
        product=product, name='Paperback', sku=f'{product.sku}-PB',
        price=Money(Decimal('12'), 'USD'),
    )  # fmt: skip
    return pdf, paperback


class _Theme(TestCase):
    def use_theme(self, name):
        override = override_settings(MORPHEUS_ACTIVE_THEME=name)
        override.enable()
        self.addCleanup(override.disable)
        previous = theme_registry._active_name
        self.addCleanup(setattr, theme_registry, '_active_name', previous)
        theme_registry.set_active(name)


class BlockTests(_Theme):
    def block(self, html: str) -> str:
        match = re.search(rf'<div[^>]*{MARKER}.*?</div>', html, re.S)
        return match.group(0) if match else ''

    def test_block_renders_rule_text_under_dot_books_and_dawnchild(self):
        book = make_book(
            'styles', author='Agatha Christie', sale_rule='only', sale_countries=['US']
        )
        pdf, paperback = _variants(book)
        for theme in ('dot_books', 'dawnchild'):
            with self.subTest(theme=theme):
                self.use_theme(theme)
                html = self.client.get('/products/styles/').content.decode()
                block = self.block(html)
                self.assertIn('Sold in: United States', block)
                self.assertIn(f'data-product-id="{book.product_id}"', block)
                self.assertIn(str(pdf.pk), block)
                self.assertNotIn(str(paperback.pk), block)

    def test_except_and_nowhere(self):
        make_book('except', author='A', sale_rule='except', sale_countries=['DE'])
        make_book('nowhere', author='B', sale_rule='only', sale_countries=[])
        self.use_theme('dot_books')
        self.assertIn(
            'Not sold in: Germany',
            self.block(self.client.get('/products/except/').content.decode()),
        )
        self.assertIn(
            'Not sold in any country yet',
            self.block(self.client.get('/products/nowhere/').content.decode()),
        )

    def test_block_absent_without_rule(self):
        make_book('plain', author='C')
        self.use_theme('dot_books')
        self.assertNotIn(MARKER, self.client.get('/products/plain/').content.decode())
        make_book('free', author='D', sale_rule='everywhere')
        self.assertNotIn(MARKER, self.client.get('/products/free/').content.decode())

    def test_script_has_nonce(self):
        make_book('styles', author='Agatha Christie', sale_rule='only', sale_countries=['US'])
        self.use_theme('dot_books')
        html = self.client.get('/products/styles/').content.decode()
        scripts = re.findall(r'<script[^>]*data-book-sale-check[^>]*>', html)
        self.assertEqual(len(scripts), 1)
        self.assertIn('nonce="', scripts[0])


class SaleCheckTests(TestCase):
    def test_sale_check_private_and_answers(self):
        book = make_book('styles', sale_rule='only', sale_countries=['US'])
        url = f'/books/sale-check/{book.product_id}/'

        blocked = self.client.get(url, HTTP_CF_IPCOUNTRY='DE')
        self.assertEqual(blocked.status_code, 200)
        self.assertIn('no-store', blocked['Cache-Control'])
        self.assertIn('private', blocked['Cache-Control'])
        data = blocked.json()
        self.assertEqual((data['sold'], data['country']), (False, 'DE'))
        self.assertIn('Germany', data['message'])

        allowed = self.client.get(url, HTTP_CF_IPCOUNTRY='US').json()
        self.assertEqual((allowed['sold'], allowed['country']), (True, 'US'))

        unknown = self.client.get(url).json()
        self.assertEqual((unknown['sold'], unknown['country']), (True, ''))

    def test_product_without_rule_is_sold(self):
        book = make_book('plain')
        data = self.client.get(
            f'/books/sale-check/{book.product_id}/', HTTP_CF_IPCOUNTRY='DE'
        ).json()
        self.assertTrue(data['sold'])
