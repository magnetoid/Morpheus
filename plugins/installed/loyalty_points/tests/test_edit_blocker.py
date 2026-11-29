"""An order partly paid with loyalty points keeps its lines (orders/editing.py)."""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.loyalty_points.models import PointsTransaction
from plugins.installed.orders.editing import editable_reason
from plugins.installed.orders.models import Order


class PointsEditBlockerTests(TestCase):
    def setUp(self):
        money = Money(Decimal('30.00'), 'USD')
        self.order = Order.objects.create(email='c@example.com', subtotal=money, total=money)
        self.customer = get_user_model().objects.create_user(username='pts', password='x')

    def test_an_order_no_points_paid_for_can_be_edited(self):
        PointsTransaction.objects.create(
            customer=self.customer,
            points=30,
            reason='earn_order',
            order_number=self.order.order_number,
        )
        self.assertEqual(editable_reason(self.order), '')

    def test_an_order_points_paid_part_of_cannot(self):
        PointsTransaction.objects.create(
            customer=self.customer,
            points=-200,
            reason='spend_order',
            order_number=self.order.order_number,
        )
        self.assertIn('loyalty points', editable_reason(self.order))
