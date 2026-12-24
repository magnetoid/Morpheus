"""The quick checkout's order summary says what is being bought, in every theme.

The travel themes' copy asked the cart for fields it never had (`item.productName`,
`cart.total`), so the summary listed blank lines and a blank total, and it had no code
box, no place for an app's row and no waiver tick. Each theme's summary is checked for
the same parts.
"""

from __future__ import annotations

from decimal import Decimal

from django.apps import apps
from django.test import TestCase, override_settings
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from themes.registry import theme_registry

THEMES = ['dot_books', 'supernatural_shop', 'irving_survival', 'dawnchild', 'hyper']
if apps.is_installed('plugins.installed.booking_marketplace'):
    THEMES += ['montenegro', 'croatia']


class CheckoutSummaryTests(TestCase):
    def setUp(self):
        product = Product.objects.create(
            name='Zephyr Field Notebook', slug='zephyr-notebook', sku='ZEPHYR-1',
            price=Money(Decimal('12.34'), 'USD'), status='active',
        )  # fmt: skip
        self.client.post(f'/cart/add/{product.id}/', {'quantity': 2})

    def use_theme(self, name):
        override = override_settings(MORPHEUS_ACTIVE_THEME=name)
        override.enable()
        self.addCleanup(override.disable)
        previous = theme_registry._active_name
        self.addCleanup(setattr, theme_registry, '_active_name', previous)
        theme_registry.set_active(name)

    def test_the_summary_names_the_goods_and_the_total(self):
        for theme in THEMES:
            with self.subTest(theme=theme):
                self.use_theme(theme)
                body = self.client.get('/checkout/quick/').content.decode()
                summary = body[body.index('aria-label="Order summary"') :]
                self.assertIn('Zephyr Field Notebook', summary)
                # 2 × 12.34: the line, and the total at the foot of the summary.
                self.assertGreaterEqual(summary.count('24.68'), 2, summary[:1500])

    def test_the_summary_takes_a_code_and_an_apps_row(self):
        for theme in THEMES:
            with self.subTest(theme=theme):
                self.use_theme(theme)
                body = self.client.get('/checkout/quick/').content.decode()
                self.assertIn('/checkout/coupon/apply/', body)
                # The gift cards app's row (slot checkout_summary_extra).
                self.assertIn('/checkout/gift-card/apply/', body)
