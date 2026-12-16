"""A draft goes live at the date and time the merchant set, once, and only as a draft."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.test import TestCase
from django.utils import timezone
from djmoney.money import Money

from core.agents.tools import ToolError
from plugins.installed.catalog.models import Product
from plugins.installed.catalog.tasks import publish_due


class PublishDueTests(TestCase):
    def _product(self, slug, **kw):
        return Product.objects.create(
            name=slug, slug=slug, sku=slug, price=Money(5, 'EUR'), **{'status': 'draft', **kw}
        )

    def test_a_due_draft_is_published_and_a_later_one_waits(self):
        now = timezone.now()
        due = self._product('due', publish_at=now - timedelta(minutes=1))
        later = self._product('later', publish_at=now + timedelta(hours=1))
        plain = self._product('plain')
        self.assertEqual(publish_due(), 1)
        for p in (due, later, plain):
            p.refresh_from_db()
        self.assertEqual((due.status, due.publish_at), ('active', None))
        self.assertEqual((later.status, plain.status), ('draft', 'draft'))
        self.assertIsNotNone(later.publish_at)

    def test_publishing_tells_the_other_apps(self):
        from unittest import mock

        self._product('due', publish_at=timezone.now() - timedelta(minutes=1))
        with mock.patch('plugins.installed.catalog.signals.hook_registry.fire') as fire:
            publish_due()
        self.assertIn('product.updated', [c.args[0] for c in fire.call_args_list])

    def test_another_status_forgets_the_date(self):
        p = self._product('old', publish_at=timezone.now() + timedelta(days=1))
        p.status = 'archived'
        p.save(update_fields=['status', 'updated_at'])
        p.refresh_from_db()
        self.assertIsNone(p.publish_at)

    def test_it_is_scheduled(self):
        tasks = [e['task'] for e in settings.CELERY_BEAT_SCHEDULE.values()]
        self.assertIn('catalog.publish_due', tasks)


class ScheduleToolTests(TestCase):
    def setUp(self):
        from core.models import StoreSettings

        StoreSettings.objects.create(timezone='Europe/Belgrade')
        self.product = Product.objects.create(
            name='P', slug='p', sku='P', price=Money(5, 'EUR'), status='draft'
        )

    def _run(self, **kw):
        from plugins.installed.catalog.agent_tools import products_schedule_publish_tool

        out = products_schedule_publish_tool.invoke({'slug': 'p', **kw})
        self.product.refresh_from_db()
        return out

    def test_a_time_with_no_zone_is_the_stores_clock(self):
        self._run(publish_at='2031-01-10T10:00')
        self.assertEqual(self.product.publish_at.isoformat(), '2031-01-10T09:00:00+00:00')

    def test_empty_cancels(self):
        self._run(publish_at='2031-01-10T10:00Z')
        self._run(publish_at='')
        self.assertIsNone(self.product.publish_at)

    def test_refusals(self):
        for bad in ('2001-01-01T10:00', 'tomorrow'):
            with self.assertRaises(ToolError):
                self._run(publish_at=bad)
        self.product.status = 'active'
        self.product.save()
        with self.assertRaises(ToolError):
            self._run(publish_at='2031-01-10T10:00')

    def test_publishing_asks_the_merchant_first(self):
        from plugins.installed.catalog.agent_tools import products_schedule_publish_tool

        self.assertTrue(products_schedule_publish_tool.requires_approval)
