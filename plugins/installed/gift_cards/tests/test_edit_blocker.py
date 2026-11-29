"""An order partly paid with a gift card keeps its lines (orders/editing.py).

The card's spend was sized to the order as it was placed, and a refund gives it
back in proportion to that total, so an edit that moved the total would leave
the card over- or under-spent.
"""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.gift_cards import services
from plugins.installed.orders.editing import editable_reason
from plugins.installed.orders.models import Order


def _usd(n):
    return Money(Decimal(str(n)), 'USD')


class GiftCardEditBlockerTests(TestCase):
    def setUp(self):
        self.order = Order.objects.create(email='c@example.com', subtotal=_usd(30), total=_usd(30))

    def test_an_order_no_card_paid_for_can_be_edited(self):
        self.assertEqual(editable_reason(self.order), '')

    def test_an_order_a_card_paid_part_of_cannot(self):
        card = services.issue(amount=_usd(50))
        services.redeem(code=card.code, amount=_usd(10), reference=self.order.order_number)
        self.assertIn('gift card', editable_reason(self.order))

    def test_a_card_spent_on_another_order_changes_nothing(self):
        card = services.issue(amount=_usd(50))
        services.redeem(code=card.code, amount=_usd(10), reference='MRP00000000')
        self.assertEqual(editable_reason(self.order), '')
