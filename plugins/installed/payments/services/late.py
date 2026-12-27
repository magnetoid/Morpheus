"""A payment that succeeds on an order it should not pay (v0.238.4).

Both gateways confirm a payment through ``record_success`` (inside their
transaction, the payment's row locked) and ``after_success`` (once it has
committed). An open, unpaid order is paid as always. Two cases are not:

- the order is closed (the unpaid-order sweep cancels after an hour, so a slow
  3-D Secure or PayPal approval can land on a cancelled order). It is never
  revived and no ``ORDER_PAID`` fires; the money is paid back, or kept for the
  merchant to decide, as payments' ``paid_after_cancel`` says;
- the order was already paid (a second tab, a retry, or marked paid by hand).
  It is not paid again; the timeline says a second payment arrived.
"""

from __future__ import annotations

import logging

from core.staff_alerts import tell_staff
from plugins.installed.payments.services.capture import CLOSED_STATUSES, PAID_STATUSES, _setting

logger = logging.getLogger('morpheus.payments.late')

AFTER_CANCEL_CHOICES = ('refund', 'keep')
#: Before this payment the order showed no money taken; 'authorized' is a hold
#: that was charged while the order closed.
_NOT_TAKEN = ('', 'unpaid', 'released', 'authorized')


def after_cancel() -> str:
    mode = str(_setting('paid_after_cancel', 'refund') or 'refund')
    return mode if mode in AFTER_CANCEL_CHOICES else 'refund'


def record_success(tx):
    """Mark ``tx``'s order paid, unless it must not be. Call inside the
    transaction that just set ``tx`` SUCCEEDED. Returns ``(order, problem)``:
    ``''`` when the order was paid, ``'closed'`` or ``'duplicate'`` when not."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415
    from plugins.installed.payments.models import PaymentTransaction  # noqa: PLC0415

    order = Order.objects.select_for_update().get(pk=tx.order_id)
    if order.status in CLOSED_STATUSES:
        if (order.payment_status or '') in _NOT_TAKEN:
            # The money was taken, and the refund form needs to know.
            order.payment_status = 'paid'
            order.save(update_fields=['payment_status'])
        return order, 'closed'
    paid_already = (
        order.payment_status in PAID_STATUSES
        or PaymentTransaction.objects.filter(
            order=order, status=PaymentTransaction.Status.SUCCEEDED
        )
        .exclude(pk=tx.pk)
        .exists()
    )
    if paid_already:
        return order, 'duplicate'
    # Order.status is a protected FSMField: advance it through confirm(),
    # which also logs ORDER_CONFIRMED.
    order.payment_status = 'paid'
    if order.status == 'pending':
        order.confirm()
        order.save(update_fields=['payment_status', 'status'])
    else:
        order.save(update_fields=['payment_status'])
    return order, ''


def _tell(order, title: str, body: str) -> None:
    tell_staff(
        'payments.problem',
        title,
        body,
        url=f'/dashboard/orders/{order.order_number}/',
        subject=f'order:{order.pk}',
    )


def after_success(order, tx, problem: str) -> None:
    """What follows a payment ``record_success`` did not let pay its order."""
    if problem == 'duplicate':
        order.log_event(
            'PAYMENT_DUPLICATE',
            message=f'A second payment of {tx.amount} arrived for an order already paid; '
            'refund one of them if the customer paid twice.',
        )
        _tell(
            order,
            f'Paid twice: order #{order.order_number}',
            f'A second payment of {tx.amount} arrived. Refund one of them if the customer '
            'paid twice.',
        )
        return
    if problem != 'closed':
        return
    if after_cancel() == 'keep':
        order.log_event(
            'PAYMENT_CHARGED_AFTER_CLOSE',
            message=f'{tx.amount} was paid after the order was {order.status}; '
            'refund it if the customer should not pay.',
        )
        _tell(
            order,
            f'Paid after it was closed: order #{order.order_number}',
            f'{tx.amount} arrived for an order that was {order.status}. Send the goods or '
            'refund it.',
        )
        return
    order.log_event(
        'PAYMENT_CHARGED_AFTER_CLOSE',
        message=f'{tx.amount} was paid after the order was {order.status}; paying it back.',
    )
    from plugins.installed.orders.refunds import RefundService  # noqa: PLC0415

    try:
        refund = RefundService.process(
            order=order,
            amount=tx.amount,
            reason='other',
            notes=f'Paid after the order was {order.status} ({tx.provider_transaction_id})',
        )
        done = bool(refund.is_processed)
    except Exception:  # noqa: BLE001 — the merchant is told on the timeline
        logger.exception('payments: refund of a late payment on %s failed', order.order_number)
        done = False
        # A refund the gateway refused is told by RefundService; this one never got there.
        _tell(
            order,
            f'Refund needed: order #{order.order_number}',
            f'{tx.amount} was paid after the order was {order.status} and could not be '
            'paid back by itself. Refund it from the order.',
        )
    if not done:
        order.log_event(
            'PAYMENT_REFUND_NEEDED',
            message=f'{tx.amount} paid after the order was {order.status} could not be paid '
            'back automatically; refund it from Issue refund.',
        )
