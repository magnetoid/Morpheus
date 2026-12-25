"""Back in stock, the second time (v0.238.5): asking again is answered again,
and an email that could not be sent is tried at the next restock."""

from __future__ import annotations

from unittest import mock

from django.core import mail
from django.test import TestCase
from django.utils import timezone

from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.inventory.models import (
    BackInStockSubscription,
    StockLevel,
    StockMovement,
    Warehouse,
)
from plugins.installed.inventory.tasks import notify_back_in_stock


class BackInStockAgainTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Atlas', slug='bis-atlas', sku='BIS-1', status='active', price=10
        )
        variant = ProductVariant.objects.create(product=self.product, name='Std', sku='BIS-V1')
        wh = Warehouse.objects.create(name='Main', code='BISM', is_default=True)
        self.level = StockLevel.objects.create(variant=variant, warehouse=wh, quantity=0)

    def test_asking_again_after_an_email_is_answered_again(self):
        sub = BackInStockSubscription.objects.create(
            product=self.product, email='fan@example.com', notified_at=timezone.now()
        )
        response = self.client.post(
            f'/back-in-stock/subscribe/{self.product.id}/', {'email': 'fan@example.com'}
        )
        self.assertEqual(response.status_code, 302)
        sub.refresh_from_db()
        self.assertIsNone(sub.notified_at)
        with self.captureOnCommitCallbacks(execute=True):
            StockMovement.record(self.level, 'receive', 5, reference='PO-1')
        self.assertEqual([m.to for m in mail.outbox], [['fan@example.com']])

    def test_an_email_that_failed_is_not_marked_sent(self):
        sub = BackInStockSubscription.objects.create(product=self.product, email='fan@example.com')
        with mock.patch('django.core.mail.send_mail', side_effect=OSError('smtp down')):
            self.assertEqual(notify_back_in_stock(str(self.product.id)), 0)
        sub.refresh_from_db()
        self.assertIsNone(sub.notified_at)

    def test_the_email_names_the_store_address_and_no_shelf(self):
        BackInStockSubscription.objects.create(product=self.product, email='fan@example.com')
        notify_back_in_stock(str(self.product.id))
        body = mail.outbox[0].body
        self.assertNotIn('shelf', body)
        self.assertIn('/products/bis-atlas/', body)
