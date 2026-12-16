"""Payments' part in editing an order (orders/editing.py).

A card payment that was started holds an intent for the amount the order had,
and a declined card leaves that intent open for another try: an order with one
keeps its lines. And the "your order was updated" email carries the payment
link while the order is one a link can pay.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from djmoney.money import Money

from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.orders.editing import editable_reason
from plugins.installed.orders.models import Order
from plugins.installed.payments.models import PaymentTransaction
from plugins.installed.payments.services import routing


def _usd(n):
    return Money(Decimal(str(n)), 'USD')


class PaymentStartedEditBlockerTests(TestCase):
    def setUp(self):
        self.order = Order.objects.create(email='c@example.com', subtotal=_usd(30), total=_usd(30))

    def _tx(self, status):
        return PaymentTransaction.objects.create(order=self.order, amount=_usd(30), status=status)

    def test_an_order_no_card_payment_was_started_for_can_be_edited(self):
        self.assertEqual(editable_reason(self.order), '')

    def test_a_payment_that_is_open_or_was_declined_keeps_the_lines(self):
        status = PaymentTransaction.Status
        for started in (status.PENDING, status.AUTHORIZED, status.FAILED):
            with self.subTest(status=started):
                tx = self._tx(started)
                self.assertIn('card payment was started', editable_reason(self.order))
                tx.delete()

    def test_a_hold_that_was_given_back_no_longer_does(self):
        self._tx(PaymentTransaction.Status.RELEASED)
        self.assertEqual(editable_reason(self.order), '')


class _Gateway:
    """A gateway that notes what it was asked, and what the order's row said
    while it was asked."""

    on_credit = False

    def __init__(self, slug='stripe'):
        self.slug = slug
        self.asked = []

    def create_payment_intent(self, *, order, **kwargs):
        stored = Order.objects.get(pk=order.pk)
        self.asked.append((order.total.amount, routing.payment_starting(stored)))
        return {'success': True, 'client_secret': 'cs_test'}


class PaymentBeingStartedTests(TestCase):
    """The gateway is asked for the order's amount before the payment has a row.

    An edit that committed in that gap left the customer paying the old amount
    for the new order. The start is written on the order under its row lock
    (the edit's blocker reads it there), with the amount read again.
    """

    def setUp(self):
        self.order = Order.objects.create(
            email='c@example.com', subtotal=_usd(30), total=_usd(30), metadata={'kept': 'yes'}
        )

    def _start(self, gateway):
        with mock.patch.object(routing, 'resolve_gateway', return_value=gateway):
            return routing.create_payment_intent_for(self.order, gateway.slug)

    def _stored(self):
        return Order.objects.get(pk=self.order.pk)

    def test_an_order_whose_payment_is_being_started_keeps_its_lines(self):
        gateway = _Gateway()
        result = self._start(gateway)

        self.assertTrue(result['success'])
        self.assertEqual(gateway.asked, [(Decimal('30.00'), True)])
        # Whoever loads the order now reads it, and so does the copy in hand.
        self.assertIn('starting to pay', editable_reason(self._stored()))
        self.assertIn('starting to pay', editable_reason(self.order))
        self.assertEqual(self._stored().metadata['kept'], 'yes')

    def test_the_mark_is_on_the_order_not_in_the_cache(self):
        # Production lets a cache error pass without a word; a mark kept there
        # could silently not exist while the gateway is asked.
        dead = mock.Mock(side_effect=ConnectionError('down'))
        with mock.patch.multiple(cache, set=dead, get=dead, add=dead):
            self._start(_Gateway())
            self.assertIn('starting to pay', editable_reason(self._stored()))

    def test_the_mark_wears_off_and_a_broken_one_holds_nothing(self):
        long_ago = (timezone.now() - timedelta(seconds=routing.STARTING_S + 5)).isoformat()
        for stamp in (long_ago, 'not a time', '2026-11-29T10:00:00', 7):
            with self.subTest(stamp=stamp):
                Order.objects.filter(pk=self.order.pk).update(
                    metadata={routing.STARTING_KEY: stamp}
                )
                self.assertEqual(editable_reason(self._stored()), '')

    def test_an_order_edited_a_moment_before_is_not_charged_its_old_amount(self):
        # The pay page loaded the order, then an edit committed.
        Order.objects.filter(pk=self.order.pk).update(total=_usd(45))
        gateway = _Gateway()
        result = self._start(gateway)

        self.assertFalse(result['success'])
        self.assertIn('changed a moment ago', result['error'])
        self.assertEqual(gateway.asked, [])
        self.assertNotIn(routing.STARTING_KEY, self._stored().metadata)

    def test_a_total_the_database_rounded_is_not_an_edit(self):
        # Checkout hands over the copy it just made; a stray third decimal on it
        # must not turn the customer away.
        self.order.total = Money(Decimal('30.004'), 'USD')
        gateway = _Gateway()
        self.assertTrue(self._start(gateway)['success'])
        self.assertEqual(len(gateway.asked), 1)

    def test_an_offline_method_asks_nobody_and_holds_nothing(self):
        gateway = _Gateway('cod')
        self._start(gateway)

        self.assertEqual(gateway.asked, [(Decimal('30.00'), False)])
        self.assertEqual(editable_reason(self._stored()), '')


class EditEmailPaymentLinkTests(TestCase):
    def _links(self, order, key='order_edited'):
        return hook_registry.filter(MorpheusEvents.ORDER_EMAIL_LINKS, [], order=order, key=key)

    def _order(self, **fields):
        return Order.objects.create(
            email='c@example.com', subtotal=_usd(30), total=_usd(30), **fields
        )

    def test_an_order_a_link_can_pay_gets_its_link(self):
        order = self._order(payment_gateway='stripe')
        links = [link for link in self._links(order) if link['label'] == 'Pay for your order']
        self.assertEqual(len(links), 1)
        self.assertTrue(links[0]['url'].endswith(f'/pay/{order.public_token}/'))

    def test_an_order_paid_on_delivery_or_already_paid_gets_none(self):
        for fields in ({'payment_gateway': 'cod'}, {'payment_status': 'paid'}):
            with self.subTest(fields=fields):
                labels = [link['label'] for link in self._links(self._order(**fields))]
                self.assertNotIn('Pay for your order', labels)

    def test_other_emails_are_left_alone(self):
        order = self._order(payment_gateway='stripe')
        labels = [link['label'] for link in self._links(order, key='order_placed')]
        self.assertNotIn('Pay for your order', labels)
