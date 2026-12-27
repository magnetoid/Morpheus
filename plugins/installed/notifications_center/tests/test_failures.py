"""What failed reaches the bell, once, and only whom it concerns."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase

from core.hooks import MorpheusEvents, hook_registry
from core.models import WebhookEndpoint
from core.staff_alerts import tell_staff
from plugins.installed.notifications_center import services
from plugins.installed.notifications_center.models import Notification


class StaffAlertTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(
            username='a@example.com', email='a@example.com', password='x', is_staff=True
        )

    def tell(self, **kw):
        with self.captureOnCommitCallbacks(execute=True):
            tell_staff(
                kw.pop('kind', 'orders.refund_failed'),
                kw.pop('title', 'Refund not paid back: order #1001'),
                'Try again.',
                url='/dashboard/orders/1001/',
                subject=kw.pop('subject', 'refund:1'),
            )

    def test_it_is_in_the_bell_with_its_level_and_stacks(self):
        self.tell()
        self.tell()
        n = Notification.objects.get(user=self.staff)
        self.assertEqual((n.level, n.count, n.action_url), ('urgent', 2, '/dashboard/orders/1001/'))

    def test_nothing_is_said_about_work_that_was_rolled_back(self):
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    tell_staff('orders.refund_failed', 'x')
                    raise RuntimeError
            except RuntimeError:
                pass
        self.assertFalse(Notification.objects.exists())

    def test_it_never_goes_to_a_webhook(self):
        """A failed webhook told to an endpoint that takes everything fails again, for ever."""
        WebhookEndpoint.objects.create(
            name='all', url='https://example.com/x', events=['*'], is_active=True
        )
        with (
            patch('django.core.cache.cache.get', return_value=None),
            patch.object(type(hook_registry), '_deliver_one') as sent,
        ):
            self.tell(kind='webhooks.failed')
        sent.assert_not_called()

    def test_every_failure_kind_has_a_label_and_a_reader(self):
        for kind in services.FAILURES:
            self.assertIn(kind, services.KINDS)
            self.assertIn(kind, services.CAPABILITIES)

    def test_enforced_roles_keep_an_order_alert_from_who_may_not_see_orders(self):
        with patch.object(services, 'viewer', lambda user: lambda cap: cap != 'orders.read'):
            self.tell()
            self.assertFalse(Notification.objects.exists())
            self.assertNotIn('orders.new', dict(services.known_kinds(self.staff)))

    def test_declined_cards_share_one_stack(self):
        for number in ('1', '2'):
            hook_registry.fire(
                MorpheusEvents.PAYMENT_FAILED,
                order=SimpleNamespace(
                    order_number=number,
                    total='$5',
                    email='b@example.com',
                    log_event=lambda *a, **k: None,
                ),
                payment=None,
                error='declined',
            )
        n = Notification.objects.get(kind='payments.declined')
        self.assertEqual((n.count, n.level), (2, 'info'))
        self.assertIn('#2', n.title)
