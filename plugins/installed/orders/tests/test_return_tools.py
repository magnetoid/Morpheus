"""Linda closes returns and records payments (v0.211.0)."""

from __future__ import annotations

from unittest import mock

from djmoney.money import Money

from core.hooks import MorpheusEvents, hook_registry
from morpheus.core import ToolError
from plugins.installed.orders import agent_tools as t
from plugins.installed.orders.services import mark_paid_by_hand
from plugins.installed.orders.tests.test_return_close import _Base


class ReturnToolTests(_Base):
    def test_money_and_status_tools_ask_first(self):
        for tool in (
            t.approve_return_tool,
            t.reject_return_tool,
            t.close_return_tool,
            t.orders_mark_paid_tool,
        ):
            self.assertTrue(tool.requires_approval, tool.name)

    def _rma(self, state):
        self.rr.state = state
        self.rr.save()
        return self.rr.rma_number

    def test_approve_keeps_the_orders_currency_and_who_decided(self):
        rma = self._rma('requested')
        self.order.total = Money(10, 'EUR')
        self.order.save()
        t.approve_return_tool.handler(
            rma_number=rma, refund_amount=4, context={'user': self.customer}
        )
        self.rr.refresh_from_db()
        self.assertEqual(self.rr.refund_amount, Money(4, 'EUR'))
        self.assertEqual(self.rr.decided_by, self.customer)
        with self.assertRaises(ToolError):  # decided already
            t.approve_return_tool.handler(rma_number=rma)

    def test_an_old_approval_pays_back_in_the_orders_currency(self):
        rma = self._rma('approved')
        self.order.total = Money(10, 'EUR')
        self.order.save()
        type(self.rr).objects.update(refund_amount=4, refund_amount_currency='USD')
        t.close_return_tool.handler(rma_number=rma, outcome='refund')
        self.rr.refresh_from_db()
        self.assertEqual(self.rr.refund.amount, Money(4, 'EUR'))

    def test_credit_is_never_more_than_is_left_of_the_order(self):
        from plugins.installed.orders.models import Refund
        from plugins.installed.orders.store_credit import balance

        Refund.objects.create(order=self.order, amount=Money(8, 'USD'), is_processed=True)
        t.close_return_tool.handler(rma_number=self._rma('approved'), outcome='store_credit')
        self.assertEqual(balance(self.customer), Money(2, 'USD'))

    def test_approve_refuses_more_than_the_order(self):
        with self.assertRaises(ToolError):
            t.approve_return_tool.handler(rma_number=self._rma('requested'), refund_amount=11)

    def test_reject(self):
        out = t.reject_return_tool.handler(rma_number=self._rma('requested'), note='Worn').output
        self.assertEqual((out['state'], out['staff_note']), ('rejected', 'Worn'))

    def test_close_respects_the_refund_cap(self):
        rma = self._rma('approved')
        with (
            mock.patch.object(t, 'max_refund_value', return_value=5),
            self.assertRaises(ToolError),
        ):
            t.close_return_tool.handler(rma_number=rma)
        self.rr.refresh_from_db()
        self.assertEqual(self.rr.state, 'approved')

    def test_close_refunds(self):
        out = t.close_return_tool.handler(rma_number=self._rma('approved'), outcome='refund')
        self.assertEqual(out.output['state'], 'refunded')
        self.assertIn('10', out.output['refund']['amount'])

    def test_a_fee_never_adds_to_the_refund(self):
        rma = self._rma('approved')
        for fee in (-20, float('nan'), float('inf')):
            with self.assertRaises(ToolError, msg=fee):
                t.close_return_tool.handler(rma_number=rma, outcome='refund', fee=fee)
        self.rr.refresh_from_db()
        self.assertEqual(self.rr.state, 'approved')

    def test_an_exchange_nobody_asked_for_is_refused(self):
        with self.assertRaises(ToolError):
            t.close_return_tool.handler(rma_number=self._rma('approved'), outcome='exchange')

    def test_get(self):
        out = t.get_return_tool.handler(rma_number=self._rma('approved')).output
        self.assertEqual(out['lines'][0]['product'], 'Zephyr Atlas')


class MarkPaidTests(_Base):
    def setUp(self):
        super().setUp()
        event, self.paid = MorpheusEvents.ORDER_PAID, []
        saved = list(hook_registry._handlers.get(event, []))
        self.addCleanup(lambda: hook_registry._handlers.__setitem__(event, saved))
        hook_registry.register(event, lambda order=None, **_: self.paid.append(order.pk))

    def _set(self, status):
        self.order.payment_status = status
        self.order.save()
        return self.order.order_number

    def test_paid_once(self):
        number = self._set('unpaid')
        t.orders_mark_paid_tool.handler(order_number=number)
        self.assertEqual(self.paid, [self.order.pk])
        # A copy read before that does not fire it again.
        self.order.payment_status = 'unpaid'
        self.assertFalse(mark_paid_by_hand(self.order))
        self.assertEqual(len(self.paid), 1)

    def test_a_held_or_refunded_order_is_refused(self):
        for status in ('authorized', 'refunded', 'partially_refunded', 'paid'):
            with self.assertRaises(ToolError):
                t.orders_mark_paid_tool.handler(order_number=self._set(status))
        self.assertEqual(self.paid, [])

    def test_tracking(self):
        t.orders_set_tracking_tool.handler(
            order_number=self.order.order_number, tracking_number='X9'
        )
        self.assertEqual(type(self.order).objects.get().tracking_number, 'X9')
