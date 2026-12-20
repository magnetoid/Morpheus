"""Under every theme, a product sold by quote shows "Price on request", no price and no
cart form, on its page and in a listing; any other product is unchanged (v0.228.0)."""

from __future__ import annotations

from django.apps import apps
from django.test import TestCase, override_settings
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.quote_requests.selling import mark
from themes.registry import theme_registry

THEMES = ['dot_books', 'supernatural_shop', 'irving_survival', 'dawnchild', 'hyper']
if apps.is_installed('plugins.installed.booking_marketplace'):
    THEMES += ['montenegro', 'croatia']


class SoldByQuoteCardTests(TestCase):
    def setUp(self):
        self.chamber = Product.objects.create(
            name='Oxy chamber', slug='oxy-chamber', sku='OXY', status='active',
            price=Money(7777, 'USD'),
        )  # fmt: skip
        mark(self.chamber, True)
        self.mug = Product.objects.create(
            name='Plain mug', slug='plain-mug', sku='MUG', status='active', price=Money(8, 'USD')
        )

    def use_theme(self, name):
        override = override_settings(MORPHEUS_ACTIVE_THEME=name)
        override.enable()
        self.addCleanup(override.disable)
        previous = theme_registry._active_name
        self.addCleanup(setattr, theme_registry, '_active_name', previous)
        theme_registry.set_active(name)

    def test_the_product_page(self):
        for theme in THEMES:
            with self.subTest(theme=theme):
                self.use_theme(theme)
                html = self.client.get('/products/oxy-chamber/').content.decode()
                self.assertIn('Price on request', html)
                self.assertNotIn(f'/cart/add/{self.chamber.pk}/', html)
                self.assertNotIn('7,777', html)
                mug = self.client.get('/products/plain-mug/').content.decode()
                self.assertIn(f'/cart/add/{self.mug.pk}/', mug)
                self.assertNotIn('Price on request', mug)

    def test_the_listing(self):
        for theme in THEMES:
            with self.subTest(theme=theme):
                self.use_theme(theme)
                html = self.client.get('/products/').content.decode()
                self.assertIn('Oxy chamber', html)
                self.assertIn('Price on request', html)
                self.assertNotIn(f'/cart/add/{self.chamber.pk}/', html)
                self.assertNotIn('7,777', html)
                self.assertIn('Plain mug', html)  # Dawnchild's shelf has no cart buttons
