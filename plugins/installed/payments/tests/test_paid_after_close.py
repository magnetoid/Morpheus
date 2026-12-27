"""A payment that lands on a closed or already-paid order (v0.238.4).

Unpaid orders are cancelled after an hour, so a slow payer's card could succeed
on a dead order: it was marked paid and "order paid" fired, and nothing gave
the money back. Now the order is never revived: the payment is recorded, said
on the timeline, and paid back (payments' ``paid_after_cancel``).
"""

from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.test import TestCase
from djmoney.money import Money

from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.orders.models import Order
from plugins.installed.payments.gateways.stripe_gateway import StripeGateway
from plugins.installed.payments.models import PaymentTransaction
from plugins.installed.payments.services import paypal
from plugins.installed.payments.services.stripe import PaymentService
from plugins.registry import app_registry


def _order(intent='pi_late_1', provider='stripe', gateway='stripe'):
    order = Order.objects.create(
        email='late@example.com',
        subtotal=Money(Decimal('10'), 'USD'),
        total=Money(Decimal('10'), 'USD'),
        payment_gateway=gateway,
    )
    tx = PaymentTransaction.objects.create(
        order=order, amount=order.total, provider=provider, provider_transaction_id=intent
    )
    return order, tx


def _cancel(order):
    order.cancel(reason='Unpaid for over 60 minutes')
    order.save()


class _Listening(TestCase):
    def setUp(self):
        self.payments = app_registry.get('payments')
        self.addCleanup(self.payments.invalidate_config_cache)
        self.paid = []
        self._listener = lambda order, **kw: self.paid.append(order)
        hook_registry.register(MorpheusEvents.ORDER_PAID, self._listener)
        self.addCleanup(hook_registry.unregister, MorpheusEvents.ORDER_PAID, self._listener)


class StripePaidAfterCancelTests(_Listening):
    def test_the_money_is_paid_back_and_the_order_stays_cancelled(self):
        order, tx = _order()
        _cancel(order)
        with (
            self.captureOnCommitCallbacks(execute=True),
            mock.patch.object(StripeGateway, 'refund', return_value={'success': True}) as refund,
        ):
            PaymentService._mark_transaction_success(tx.provider_transaction_id)

        order = Order.objects.get(pk=order.pk)
        tx.refresh_from_db()
        self.assertEqual(tx.status, PaymentTransaction.Status.SUCCEEDED)
        self.assertEqual(order.status, 'cancelled')
        self.assertEqual(self.paid, [])
        self.assertEqual(refund.call_count, 1)
        self.assertEqual(refund.call_args.kwargs['amount'], order.total)
        self.assertEqual(order.payment_status, 'refunded')
        self.assertTrue(order.events.filter(event_type='PAYMENT_CHARGED_AFTER_CLOSE').exists())

    def _heard(self, **patched):
        order, tx = _order(intent=f'pi_told_{len(PaymentTransaction.objects.all())}')
        _cancel(order)
        heard = []

        def listen(kind, **kw):
            heard.append(kind)

        hook_registry.register(MorpheusEvents.STAFF_ALERT, listen)
        try:
            with (
                self.captureOnCommitCallbacks(execute=True),
                mock.patch.object(StripeGateway, 'refund', **patched),
            ):
                PaymentService._mark_transaction_success(tx.provider_transaction_id)
        finally:
            hook_registry.unregister(MorpheusEvents.STAFF_ALERT, listen)
        return heard

    def test_staff_hear_of_it_once_and_only_when_the_refund_fails(self):
        self.assertEqual(self._heard(return_value={'success': True}), [])
        self.assertEqual(self._heard(return_value={'success': False}), ['orders.refund_failed'])

    def test_a_payment_kept_for_the_merchant_reaches_the_bell(self):
        self.payments.set_config('paid_after_cancel', 'keep')
        self.assertEqual(self._heard(), ['payments.problem'])

    def test_a_hold_charged_while_the_order_closed_can_be_paid_back(self):
        # The card was held, and the order was cancelled while Stripe charged it.
        order, tx = _order()
        tx.status = PaymentTransaction.Status.AUTHORIZED
        tx.save(update_fields=['status'])
        order.payment_status = 'authorized'
        order.save(update_fields=['payment_status'])
        _cancel(order)
        with (
            self.captureOnCommitCallbacks(execute=True),
            mock.patch.object(StripeGateway, 'refund', return_value={'success': True}) as refund,
        ):
            PaymentService._mark_transaction_success(tx.provider_transaction_id)

        self.assertEqual(refund.call_count, 1)
        self.assertEqual(Order.objects.get(pk=order.pk).payment_status, 'refunded')

    def test_keep_only_says_so_on_the_timeline(self):
        self.payments.set_config('paid_after_cancel', 'keep')
        order, tx = _order()
        _cancel(order)
        with (
            self.captureOnCommitCallbacks(execute=True),
            mock.patch.object(StripeGateway, 'refund', return_value={'success': True}) as refund,
        ):
            PaymentService._mark_transaction_success(tx.provider_transaction_id)

        order = Order.objects.get(pk=order.pk)
        self.assertEqual(refund.call_count, 0)
        self.assertEqual(order.status, 'cancelled')
        self.assertEqual(order.payment_status, 'paid')
        self.assertEqual(self.paid, [])
        self.assertTrue(order.events.filter(event_type='PAYMENT_CHARGED_AFTER_CLOSE').exists())

    def test_a_second_payment_on_a_paid_order_does_not_pay_it_again(self):
        order, first = _order('pi_first')
        PaymentService._mark_transaction_success('pi_first')
        self.assertEqual(len(self.paid), 1)
        PaymentTransaction.objects.create(
            order=order, amount=order.total, provider='stripe', provider_transaction_id='pi_second'
        )
        with self.captureOnCommitCallbacks(execute=True):
            PaymentService._mark_transaction_success('pi_second')

        self.assertEqual(len(self.paid), 1)
        order = Order.objects.get(pk=order.pk)
        self.assertEqual(order.payment_status, 'paid')
        self.assertTrue(order.events.filter(event_type='PAYMENT_DUPLICATE').exists())

    def test_an_open_order_is_paid_as_before(self):
        order, tx = _order()
        PaymentService._mark_transaction_success(tx.provider_transaction_id)
        order = Order.objects.get(pk=order.pk)
        self.assertEqual(order.payment_status, 'paid')
        self.assertEqual(order.status, 'confirmed')
        self.assertEqual(len(self.paid), 1)


class PayPalPaidAfterCancelTests(_Listening):
    def test_a_cancelled_order_is_not_revived(self):
        self.payments.set_config('paid_after_cancel', 'keep')
        order, tx = _order('PP-1', provider='paypal', gateway='paypal')
        _cancel(order)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertFalse(paypal.mark_order_paid('PP-1'))

        order = Order.objects.get(pk=order.pk)
        tx.refresh_from_db()
        self.assertEqual(tx.status, PaymentTransaction.Status.SUCCEEDED)
        self.assertEqual(order.status, 'cancelled')
        self.assertEqual(self.paid, [])
        self.assertTrue(order.events.filter(event_type='PAYMENT_CHARGED_AFTER_CLOSE').exists())
