"""Linda renames and deletes a coupon (v0.212.0)."""

from __future__ import annotations

from django.test import TestCase

from morpheus.core import ToolError
from plugins.installed.marketing import agent_tools as t
from plugins.installed.marketing.models import Coupon


class CouponToolTests(TestCase):
    def test_rename_and_delete(self):
        for code in ('AAA', 'BBB'):
            t.create_coupon_tool.handler(code=code, discount_type='percentage', discount_value=10)
        with self.assertRaises(ToolError):
            t.update_coupon_tool.handler(code='AAA', new_code='bbb')
        with self.assertRaises(ToolError):
            t.update_coupon_tool.handler(code='AAA', discount_value=float('nan'))
        t.update_coupon_tool.handler(code='aaa', new_code='ccc')
        self.assertEqual(set(Coupon.objects.values_list('code', flat=True)), {'BBB', 'CCC'})
        t.delete_coupon_tool.handler(code='ccc')
        self.assertEqual(Coupon.objects.get().code, 'BBB')
