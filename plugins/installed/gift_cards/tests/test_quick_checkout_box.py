"""A gift card can be used in the checkout every cart links to.

The code box lived only in the three-step checkout's template (`/checkout/`), while
every theme's cart and drawer send shoppers to `/checkout/quick/`, which had none.
The app now contributes the box to that page's order summary
(`checkout_summary_extra`), so it is there in every theme and gone with the app.
"""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.gift_cards import services
from plugins.installed.orders.models import Cart
from plugins.registry import app_registry


class QuickCheckoutGiftCardTests(TestCase):
    def setUp(self):
        product = Product.objects.create(
            name='Field Book', slug='field-book', sku='FIELD-1',
            price=Money(Decimal('12.00'), 'USD'), status='active',
        )  # fmt: skip
        self.client.post(f'/cart/add/{product.id}/', {'quantity': 1})
        self.card = services.issue(amount=Money(Decimal('5.00'), 'USD'))

    def _page(self, query=''):
        return self.client.get(f'/checkout/quick/{query}').content.decode()

    def test_the_page_offers_the_code_box(self):
        self.assertIn('action="/checkout/gift-card/apply/"', self._page())

    def test_a_code_is_applied_and_shown(self):
        response = self.client.post(
            '/checkout/gift-card/apply/',
            {'code': self.card.code},
            HTTP_REFERER='http://testserver/checkout/quick/',
        )
        self.assertEqual(response['Location'], 'http://testserver/checkout/quick/')
        self.assertEqual(Cart.objects.get().gift_card_id, self.card.pk)
        body = self._page()
        self.assertIn(self.card.code, body)
        self.assertIn('action="/checkout/gift-card/remove/"', body)

    def test_a_wrong_code_says_so(self):
        response = self.client.post(
            '/checkout/gift-card/apply/',
            {'code': 'NOPE-NOPE'},
            HTTP_REFERER='http://testserver/checkout/quick/?coupon=invalid',
        )
        self.assertEqual(
            response['Location'], 'http://testserver/checkout/quick/?gift_card=invalid'
        )
        self.assertIn('data-gift-card-error', self._page('?gift_card=invalid'))

    def test_the_box_leaves_with_the_app(self):
        app_registry.deactivate('gift_cards')
        self.addCleanup(app_registry.activate, 'gift_cards')
        self.assertNotIn('/checkout/gift-card/apply/', self._page())
