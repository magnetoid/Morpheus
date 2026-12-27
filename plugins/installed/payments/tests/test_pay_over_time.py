"""The installments message: Stripe's own, and only where it can be true."""

import json
import re
from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from core.models import StoreSettings
from plugins.installed.catalog.models import Product
from plugins.installed.payments.tests.test_express_checkout import (
    FAKE_PUBLIC,
    FAKE_SECRET,
    NO_STRIPE,
    STRIPE_READY,
)
from plugins.registry import app_registry


def _config(response) -> dict:
    match = re.search(
        r'<script id="pay-over-time-config" type="application/json">(.*?)</script>',
        response.content.decode(),
        re.S,
    )
    return json.loads(match.group(1)) if match else {}


class PayOverTimeTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)
        StoreSettings.objects.create(country='US')
        self.product = self._product()
        self._set(pay_over_time=True)

    def _product(self, currency='USD', **over):
        return Product.objects.create(
            **{
                'name': 'Chamber',
                'slug': f'chamber-{currency.lower()}',
                'sku': f'CH-{currency}',
                'price': Money(Decimal('4995.00'), currency),
                'status': 'active',
                **over,
            }
        )

    def _set(self, app='payments', **values):
        plugin = app_registry.get(app)
        self.addCleanup(plugin.invalidate_config_cache)
        for key, value in values.items():
            plugin.set_config(key, value)

    def _page(self, product=None):
        response = self.client.get(f'/products/{(product or self.product).slug}/')
        self.assertEqual(response.status_code, 200)
        return response

    @STRIPE_READY
    def test_the_product_page_hands_stripe_the_price(self):
        page = self._page()
        self.assertContains(page, 'payments/pay-over-time.js')
        self.assertNotContains(page, FAKE_SECRET)
        config = _config(page)
        self.assertEqual(config['key'], FAKE_PUBLIC)
        self.assertEqual((config['amount'], config['currency']), (499500, 'USD'))
        # Stripe names the lenders of the merchant's account; the shop claims none.
        self.assertNotIn('methods', config)

    @STRIPE_READY
    def test_it_is_off_until_the_merchant_says(self):
        self._set(pay_over_time=False)
        self.assertEqual(_config(self._page()), {})

    @NO_STRIPE
    def test_no_message_while_stripe_cannot_take_the_payment(self):
        self.assertEqual(_config(self._page()), {})

    @STRIPE_READY
    def test_a_product_sold_by_quote_has_none(self):
        self._set('quote_requests', sell_by_quote='all')
        self.assertEqual(_config(self._page()), {})

    @STRIPE_READY
    def test_each_edition_carries_its_own_amount(self):
        from plugins.installed.catalog.models import ProductVariant

        product = self._product(sku='VAR', slug='panels', product_type='variable')
        small, large = (
            ProductVariant.objects.create(
                product=product, name=n, sku=f'V-{n}', price=Money(Decimal(p), 'USD')
            )
            for n, p in (('S', '500.00'), ('L', '900.00'))
        )
        self.assertEqual(
            _config(self._page(product))['variants'],
            {str(small.pk): 50000, str(large.pk): 90000},
        )

    @STRIPE_READY
    def test_the_cart_shows_it_for_the_total(self):
        self.client.post(f'/cart/add/{self.product.id}/', {'quantity': 2})
        self.assertEqual(_config(self.client.get('/cart/'))['amount'], 999000)

    @STRIPE_READY
    def test_a_free_edition_keeps_its_zero(self):
        from plugins.installed.catalog.models import ProductVariant

        product = self._product(sku='FREE', slug='guide', product_type='variable')
        free = ProductVariant.objects.create(
            product=product, name='PDF', sku='F-PDF', price=Money(0, 'USD'), requires_shipping=False
        )
        paid = ProductVariant.objects.create(
            product=product, name='Print', sku='F-PR', price=Money(Decimal('20.00'), 'USD')
        )
        self.assertEqual(
            _config(self._page(product))['variants'], {str(free.pk): 0, str(paid.pk): 2000}
        )

    @STRIPE_READY
    def test_the_cart_is_not_priced_while_it_is_off(self):
        from unittest import mock

        from plugins.installed.payments.pay_over_time import cart_offer

        self._set(pay_over_time=False)
        with mock.patch('plugins.installed.payments.express.session_cart') as asked:
            self.assertEqual(cart_offer(self.client.get('/cart/').wsgi_request), {})
            self.assertEqual(asked.call_count, 0)

    @STRIPE_READY
    def test_an_empty_cart_has_none(self):
        self.assertEqual(_config(self.client.get('/cart/')), {})
