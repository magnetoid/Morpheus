"""A shopper's browser buys a product under every goods theme (R10, v0.233.0).

The rest of the suite renders checkout with Django's test client, which runs no script,
applies no Content-Security-Policy and posts no real form. Here Chromium does what a shopper
does: the product page's own button, the cart's own link to checkout, the address typed into
the form, cash on delivery, the order button. Any script error or CSP violation on the way
fails the test.

Runs only with ``MORPHEUS_BROWSER_TESTS=1`` (CI's ``browser-checkout`` job, which fails on a
skip). ``PLAYWRIGHT_CHANNEL=chrome`` drives an installed Chrome instead of Playwright's own.
"""

from __future__ import annotations

import contextlib
import os
import re
import unittest
from decimal import Decimal

from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.orders.models import Order
from plugins.installed.payments.models import PaymentGatewayConfig
from plugins.installed.shipping.models import ShippingRate, ShippingZone
from themes.registry import theme_registry

ENABLED = os.environ.get('MORPHEUS_BROWSER_TESTS') == '1'
THEMES = ['dot_books', 'supernatural_shop', 'dawnchild', 'hyper', 'irving_survival']

# Installed before any of the page's own scripts run. Each violation goes to Python as it
# happens: one kept in the page would be lost when a submit or a click navigates away.
WATCH = """
document.addEventListener('securitypolicyviolation', e => {
  window.__morphProblem(location.href + ': CSP blocked ' + e.violatedDirective + ': '
                        + (e.blockedURI || 'inline'));
});
"""

ADDRESS = {
    'email': 'shopper@example.com',
    'first_name': 'Ada',
    'last_name': 'Lovelace',
    'address_line1': '1 Byron Street',
    'city': 'London',
    'postal_code': 'EC1A 1AA',
    'phone': '+44 20 7946 0000',
}


@unittest.skipUnless(ENABLED, 'browser tests run with MORPHEUS_BROWSER_TESTS=1')
@override_settings(STRIPE_SECRET_KEY='', STRIPE_PUBLIC_KEY='')
class BrowserCheckoutTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        # Playwright's sync API runs an event loop in this thread; Django refuses ORM calls
        # from such a thread unless told the test owns it.
        os.environ.setdefault('DJANGO_ALLOW_ASYNC_UNSAFE', 'true')
        super().setUpClass()
        from playwright.sync_api import sync_playwright  # a missing package fails, never skips

        cls._pw = sync_playwright().start()
        cls.addClassCleanup(cls._pw.stop)
        channel = os.environ.get('PLAYWRIGHT_CHANNEL') or None
        cls.browser = cls._pw.chromium.launch(channel=channel)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.product = Product.objects.create(
            name='Browser Book', slug='browser-book', sku='BR-1', status='active',
            price=Money(Decimal('12.00'), 'USD'), requires_shipping=True,
        )  # fmt: skip
        zone = ShippingZone.objects.create(name='UK', countries=['GB'])
        ShippingRate.objects.create(
            zone=zone, name='Royal Mail', computation='flat', flat_amount=Money(5, 'USD')
        )
        PaymentGatewayConfig.objects.update_or_create(slug='cod', defaults={'enabled': True})

    def _use_theme(self, name):
        override = override_settings(MORPHEUS_ACTIVE_THEME=name)
        override.enable()
        self.addCleanup(override.disable)
        previous = theme_registry._active_name
        theme_registry.set_active(name)
        self.addCleanup(setattr, theme_registry, '_active_name', previous)

    def _page(self):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        problems = []
        context.expose_function('__morphProblem', problems.append)
        context.add_init_script(WATCH)
        page = context.new_page()
        page.on('pageerror', lambda exc: problems.append(f'{page.url}: {exc}'))
        return page, problems

    def _buy(self, theme):
        page, problems = self._page()

        page.goto(f'{self.live_server_url}/products/{self.product.slug}/')
        add = page.locator(f'form[action*="/cart/add/{self.product.id}/"]').first
        # The theme may post the form itself (a drawer opens) or let the browser
        # navigate: either way the cart is read only once the add has answered.
        with page.expect_response(lambda r: '/cart/add/' in r.url and r.request.method == 'POST'):
            add.locator('button[type="submit"], input[type="submit"]').first.click()
        page.wait_for_load_state('networkidle')

        page.goto(f'{self.live_server_url}/cart/')
        self.assertIn('Browser Book', page.content(), f'{theme}: the cart has no product')
        page.locator('a[href*="/checkout"], button[formaction*="/checkout"]').first.click()
        page.wait_for_load_state('networkidle')

        for _ in range(3):  # the delivery price is shown once before it is charged
            if '/order' in page.url or '/confirmation' in page.url:
                break
            self._fill_checkout(page, theme)
        page.wait_for_load_state('networkidle')
        self.assertEqual(problems, [], f'{theme}: script errors or CSP blocks')
        return page

    def _fill_checkout(self, page, theme):
        form = page.locator('form:has(input[name="email"])').first
        for name, value in ADDRESS.items():
            field = form.locator(f'[name="{name}"]')
            if field.count() and field.first.is_visible():
                field.first.fill(value)
        country = form.locator('[name="country"]').first
        if country.evaluate('el => el.tagName') == 'SELECT':
            country.select_option('GB')
        else:
            country.fill('GB')
        cod = form.locator('input[name="payment_method"][value="cod"]')
        if cod.count():
            cod.first.check(force=True)
        form.locator('button[type="submit"], input[type="submit"]').last.click()
        # The page holds the order while a delivery price is still being asked
        # for, then sends it: wait for that before reading where we are.
        held = 'form[data-checkout-form][data-sending], form[data-checkout-form][aria-busy]'
        # A locator wait, not wait_for_function: that one evaluates a string in
        # the page, which the payment page's own CSP refuses.
        with contextlib.suppress(Exception):  # the page went on to the next one
            page.locator(held).first.wait_for(state='detached', timeout=20000)
        page.wait_for_load_state('networkidle')
        error = page.locator('.checkout-error, [role="alert"]')
        if error.count() and error.first.is_visible():
            text = error.first.inner_text().strip()
            if text and not re.search(r'deliver|shipping', text, re.I):
                self.fail(f'{theme}: checkout refused the order: {text}')

    def test_a_shopper_buys_under_every_theme(self):
        for theme in THEMES:
            with self.subTest(theme=theme):
                Order.objects.all().delete()
                self._use_theme(theme)
                page = self._buy(theme)
                order = Order.objects.filter(email=ADDRESS['email']).first()
                self.assertIsNotNone(order, f'{theme}: no order was placed ({page.url})')
                self.assertEqual(order.payment_gateway, 'cod')
                self.assertEqual(order.items.count(), 1)
                self.assertEqual(order.shipping_total.amount, Decimal('5'))
                self.assertEqual(order.total.amount, Decimal('17'))
                self.assertIn(order.order_number, page.content())
