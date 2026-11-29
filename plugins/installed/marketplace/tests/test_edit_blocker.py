"""An order split between vendors keeps its lines (orders/editing.py).

Each vendor's share (``VendorOrder``) is made from the lines as they were
placed, and credited once; an edit would leave the shares saying something else
than the order.
"""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Vendor
from plugins.installed.marketplace.models import VendorOrder
from plugins.installed.orders.editing import editable_reason
from plugins.installed.orders.models import Order


class VendorSplitEditBlockerTests(TestCase):
    def setUp(self):
        self.money = Money(Decimal('30.00'), 'USD')
        self.order = Order.objects.create(
            email='c@example.com', subtotal=self.money, total=self.money
        )

    def test_an_order_with_no_vendor_share_can_be_edited(self):
        self.assertEqual(editable_reason(self.order), '')

    def test_an_order_split_between_vendors_cannot(self):
        vendor = Vendor.objects.create(name='Hilltop Press', slug='hilltop-press')
        VendorOrder.objects.create(
            parent_order=self.order, vendor=vendor, gross=self.money, net=self.money
        )
        self.assertIn('split between vendors', editable_reason(self.order))
