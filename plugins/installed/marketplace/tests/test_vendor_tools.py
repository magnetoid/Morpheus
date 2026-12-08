"""Linda decides applications, commission and payouts (v0.211.0)."""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from djmoney.money import Money

from morpheus.core import ToolError
from plugins.installed.catalog.models import Vendor
from plugins.installed.marketplace import agent_tools as t
from plugins.installed.marketplace.models import VendorApplication, VendorPayout
from plugins.installed.marketplace.services import commission_percent


class VendorToolTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='v', email='v@example.com', password='x'
        )
        self.vendor = Vendor.objects.create(name='Acme', slug='acme')

    def test_approving_opens_a_shop_of_its_own(self):
        app = VendorApplication.objects.create(
            user=self.user, business_name='Acme', contact_email='v@example.com', description='x'
        )
        out = t.vendors_decide_application_tool.handler(
            application_id=str(app.pk), decision='approve'
        ).output
        self.assertEqual(out['status'], 'approved')
        self.assertNotEqual(out['vendor'], 'acme')  # taken
        self.assertEqual(Vendor.objects.get(owner=self.user).slug, out['vendor'])
        with self.assertRaises(ToolError):
            t.vendors_decide_application_tool.handler(application_id='nope', decision='reject')

    def test_a_long_name_still_fits_the_address(self):
        app = VendorApplication.objects.create(
            user=self.user, business_name='x' * 120, contact_email='v@example.com', description='x'
        )
        Vendor.objects.create(name='X', slug='x' * 41)
        out = t.vendors_decide_application_tool.handler(
            application_id=str(app.pk), decision='approve'
        ).output
        self.assertLessEqual(len(out['vendor']), 50)

    def test_commission(self):
        before = commission_percent(self.vendor)
        t.vendors_set_commission_tool.handler(vendor='acme', percent=0)
        self.assertEqual(commission_percent(self.vendor), Decimal('0'))
        with self.assertRaises(ToolError):
            t.vendors_set_commission_tool.handler(vendor='acme', percent=101)
        t.vendors_set_commission_tool.handler(vendor='acme')
        self.assertEqual(commission_percent(self.vendor), before)

    def test_payouts(self):
        payout = VendorPayout.objects.create(vendor=self.vendor, amount=Money(5, 'EUR'))
        row = t.vendors_payouts_tool.handler(status='pending').output['payouts'][0]
        self.assertEqual((row['amount'], row['currency']), ('5.00', 'EUR'))
        t.vendors_set_payout_status_tool.handler(payout_id=row['id'], status='failed')
        payout.refresh_from_db()
        self.assertEqual(payout.status, 'failed')
