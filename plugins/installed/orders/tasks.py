"""Order background tasks.

**Stranded reservations.** Checkout reserves stock through the fail-closed
``ORDER_RESERVE_STOCK`` gate, and the reservation is released on
``ORDER_CANCELLED`` (inventory subscribes it). But nothing ever cancelled an
order that was created and then never paid: a failed card only marks the
transaction FAILED (payments/services/stripe.py), and an abandoned redirect
leaves the order sitting ``pending`` + unpaid forever. Its units stayed reserved
for good, so `_available()` shrank with every abandoned checkout until the
merchant looked oversold on stock they still had.

This expires those orders, which fires ``ORDER_CANCELLED`` and lets the existing
subscribers do the rest — releasing the DB reservation and restoring any
gift-card / loyalty tender.
"""

from __future__ import annotations

import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger('morpheus.orders')

#: Conservative default. Long enough for a slow 3-D Secure challenge or a
#: shopper who tabs away mid-payment, short enough that a burst of abandoned
#: checkouts doesn't hold a small merchant's stock hostage for a day.
DEFAULT_EXPIRY_MINUTES = 60

#: Gateways whose orders are paid later by design — on delivery, by a bank
#: transfer the merchant reconciles by hand, or on a company's account (b2b). The sweep is for abandoned card
#: checkouts; it used to cancel every cash-on-delivery order after an hour on a
#: store whose only payment method was cash on delivery.
OFFLINE_GATEWAYS = ('cod', 'manual', 'net_terms')

#: An order whose card was charged, or authorized and held until it ships
#: (payments' capture_mode), is not an abandoned checkout.
PAID_OR_HELD = ('paid', 'authorized')


def _expiry_minutes() -> int:
    """Merchant knob, read fresh (a plugin config cache is per-process)."""
    try:
        from plugins.registry import app_registry

        plugin = app_registry.get('orders')
        raw = plugin.get_config_value('pending_order_expiry_minutes', DEFAULT_EXPIRY_MINUTES)
        return max(0, int(raw))
    except Exception:  # noqa: BLE001 — a config problem must not stop the sweep
        return DEFAULT_EXPIRY_MINUTES


#: Orders the sweep cancels per run, and how many rows it reads at a time.
_SWEEP_BATCH = 500
_SWEEP_PAGE = 1000


def _expiry_reason(order, minutes: int) -> str:
    from plugins.installed.orders.payment_deadline import KEY

    md = order.metadata if isinstance(order.metadata, dict) else {}
    if md.get(KEY):
        return 'The payment link expired unpaid — cancelled automatically.'
    return f'Unpaid for over {minutes} minutes — expired automatically.'


@shared_task(name='orders.expire_pending_orders')
def expire_pending_orders() -> int:
    """Cancel unpaid orders left ``pending`` past the expiry window.

    Returns the number cancelled. ``0`` minutes disables the sweep entirely
    (the guardrails convention), for merchants who reconcile by hand.

    Each order is cancelled in its own transaction so one bad row cannot abort
    the batch, and a paid-in-the-meantime order is re-checked under a row lock
    before cancelling — the window between selecting and cancelling is exactly
    where a late webhook lands, and cancelling a paid order would be far worse
    than leaving one stranded.
    """
    from plugins.installed.orders.models import Order

    minutes = _expiry_minutes()
    if minutes <= 0:
        return 0

    from plugins.installed.orders.payment_deadline import held, waiting_for_payment

    now = timezone.now()
    cutoff = now - timezone.timedelta(minutes=minutes)
    rows = (
        Order.objects.filter(status='pending', placed_at__lt=cutoff)
        .exclude(payment_status__in=PAID_OR_HELD)
        .exclude(payment_gateway__in=OFFLINE_GATEWAYS)
        .order_by('placed_at', 'id')
        .values_list('id', 'metadata')
    )
    # An order waiting for its payment link (a converted draft, a link the
    # customer was emailed) keeps until its deadline: orders.payment_deadline.
    # The deadline is read in Python, page by page, so a run of held orders at
    # the front of the queue never hides the abandoned checkouts behind it.
    candidates: list = []
    offset = 0
    while len(candidates) < _SWEEP_BATCH:
        page = list(rows[offset : offset + _SWEEP_PAGE])
        if not page:
            break
        candidates += [pk for pk, metadata in page if not held(metadata, now)]
        offset += len(page)
    candidates = candidates[:_SWEEP_BATCH]

    cancelled = 0
    for order_id in candidates:
        try:
            with transaction.atomic():
                order = Order.objects.select_for_update().get(pk=order_id)
                if order.status != 'pending' or order.payment_status in PAID_OR_HELD:
                    continue  # paid, held or advanced between select and lock
                if waiting_for_payment(order):
                    continue  # a payment link was sent between select and lock
                order.cancel(reason=_expiry_reason(order, minutes))
                order.save(update_fields=['status', 'cancelled_at', 'staff_notes'])
            cancelled += 1
        except Exception:  # noqa: BLE001 — one bad order must not stop the sweep
            logger.warning('orders: failed to expire order %s', order_id, exc_info=True)

    if cancelled:
        logger.info('orders: expired %s unpaid pending order(s) older than %sm', cancelled, minutes)
    return cancelled


@shared_task(name='orders.refresh_customer_totals')
def refresh_customer_totals() -> int:
    """Every contact's purchase count and lifetime value from the sales rule,
    before the 04:30 RFM rescoring reads them."""
    from plugins.installed.orders.customer_totals import refresh_all  # noqa: PLC0415

    return refresh_all()
