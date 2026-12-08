"""Linda writes a draft order (v0.211.0)."""

from __future__ import annotations

from unittest import mock

from django.test import TestCase
from djmoney.money import Money

from morpheus.core import ToolError
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.draft_orders import agent_tools as t
from plugins.installed.draft_orders import services
from plugins.installed.draft_orders.models import DraftOrder


class DraftToolTests(TestCase):
    def setUp(self):
        patch = mock.patch('core.pricing.store_currency', return_value='EUR')
        patch.start()
        self.addCleanup(patch.stop)
        product = Product.objects.create(
            name='Quill', slug='quill', sku='QU', price=Money(8, 'EUR'), status='active'
        )
        ProductVariant.objects.create(
            product=product, name='Red', sku='QU-R', price=Money(8, 'EUR')
        )
        out = t.create_draft_tool.handler(customer_email='a@example.com').output
        self.number = out['number']
        self.assertEqual(out['currency'], 'EUR')

    def add(self, **kw):
        return t.add_draft_line_tool.handler(number=self.number, **kw).output

    def test_add_and_remove(self):
        out = self.add(sku='qu-r', quantity=2)
        self.assertEqual((out['total'], out['lines'][0]['unit_price']), ('16.00', '8.00'))
        out = t.remove_draft_line_tool.handler(
            number=self.number, line_id=out['lines'][0]['id']
        ).output
        self.assertEqual((out['lines'], out['total']), ([], '0.00'))

    def test_a_products_own_sku_is_its_only_form(self):
        self.assertEqual(self.add(sku='QU')['lines'][0]['sku'], 'QU')
        self.assertIsNotNone(DraftOrder.objects.get().lines.get().variant)

    def test_refused(self):
        for bad in (
            {'sku': 'nope'},
            {'sku': 'nope', 'product_name': 'Free thing'},
            {'product_name': 'X'},
            {'product_name': 'X', 'unit_price': -1},
            {'product_name': 'X', 'unit_price': float('nan')},
            {'sku': 'QU-R', 'quantity': 0},
        ):
            with self.assertRaises(ToolError, msg=bad):
                self.add(**bad)
        self.assertFalse(DraftOrder.objects.get().lines.exists())
        with self.assertRaises(ToolError):
            t.create_draft_tool.handler(customer_email='nobody')

    def test_a_cancelled_draft_is_closed(self):
        self.add(sku='QU-R')
        t.cancel_draft_tool.handler(number=self.number)
        with self.assertRaises(ToolError):
            self.add(sku='QU-R')
        with self.assertRaises(ToolError):
            t.cancel_draft_tool.handler(number=self.number)
        with self.assertRaises(ValueError):
            services.convert_to_order(DraftOrder.objects.get())
