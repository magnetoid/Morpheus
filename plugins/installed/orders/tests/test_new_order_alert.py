"""Staff hear about a new order (v0.238.5): once per order, in the bell and,
when the store names an address, by email."""

from __future__ import annotations

from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from djmoney.money import Money

from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.customers.models import Customer
from plugins.installed.notifications_center.models import Notification
from plugins.installed.orders.models import Order
from plugins.registry import app_registry


def _order(**extra):
    return Order.objects.create(
        email='buyer@example.test',
        subtotal=Money(Decimal('30'), 'USD'),
        total=Money(Decimal('30'), 'USD'),
        **extra,
    )


@override_settings(DEFAULT_FROM_EMAIL='store@example.test')
class NewOrderAlertTests(TestCase):
    def setUp(self):
        self.orders = app_registry.get('orders')
        self.addCleanup(self.orders.invalidate_config_cache)
        self.staff = Customer.objects.create_user(
            email='staff@example.test', username='noa-staff', password='x', is_staff=True
        )
        self.received = []
        self._listener = lambda order, **kw: self.received.append(order.pk)
        hook_registry.register(MorpheusEvents.ORDER_RECEIVED, self._listener)
        self.addCleanup(hook_registry.unregister, MorpheusEvents.ORDER_RECEIVED, self._listener)

    def test_a_paid_order_is_announced_once(self):
        order = _order(payment_status='paid')
        hook_registry.fire(MorpheusEvents.ORDER_PAID, order=order)
        hook_registry.fire(MorpheusEvents.ORDER_PAID, order=order)
        self.assertEqual(self.received, [order.pk])
        bell = Notification.objects.filter(user=self.staff, kind='orders.new')
        self.assertEqual(bell.count(), 1)
        self.assertIn(order.order_number, bell.first().title)

    def test_an_unpaid_card_order_is_not_announced_when_placed(self):
        order = _order(payment_gateway='stripe')
        hook_registry.fire(MorpheusEvents.ORDER_PLACED, order=order)
        self.assertEqual(self.received, [])

    def test_a_cash_on_delivery_order_is_announced_when_placed(self):
        order = _order(payment_gateway='cod')
        hook_registry.fire(MorpheusEvents.ORDER_PLACED, order=order)
        self.assertEqual(self.received, [order.pk])

    def test_no_email_unless_the_store_names_an_address(self):
        hook_registry.fire(MorpheusEvents.ORDER_PAID, order=_order(payment_status='paid'))
        self.assertEqual([m for m in mail.outbox if m.subject.startswith('New order')], [])

    def test_the_named_address_gets_an_email(self):
        self.orders.set_config('new_order_email', 'desk@example.test')
        order = _order(payment_status='paid')
        with self.captureOnCommitCallbacks(execute=True):
            hook_registry.fire(MorpheusEvents.ORDER_PAID, order=order)
        alerts = [m for m in mail.outbox if m.to == ['desk@example.test']]
        self.assertEqual(len(alerts), 1)
        self.assertIn(order.order_number, alerts[0].subject)
