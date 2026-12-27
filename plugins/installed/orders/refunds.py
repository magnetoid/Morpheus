"""Refund + RMA (Return Merchandise Authorization) services and models.

Models live in `models.py` historically; the new `ReturnRequest` is added
here via a separate migration to keep this PR's scope tight.

Flow:
1. Customer or agent submits a `ReturnRequest` for line items they want
   to return. State: `requested`.
2. Merchant (or AccountManager agent) approves → `approved` + RMA number.
3. Items physically arrive → `received`.
4. Refund is created via `RefundService.process_for_return(...)` →
   Stripe refund call → state moves to `refunded`. Fires
   `PAYMENT_REFUNDED` + `return.refunded` events.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone
from djmoney.models.fields import MoneyField
from djmoney.money import Money

from core.staff_alerts import tell_staff
from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.orders.offline import is_offline

logger = logging.getLogger('morpheus.orders.refunds')


class ReturnRequest(models.Model):
    """Customer- or staff-initiated return."""

    STATE_CHOICES = [
        ('requested', 'Requested'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('received', 'Received'),
        ('refunded', 'Refunded'),
        ('cancelled', 'Cancelled'),
    ]
    REASON_CHOICES = [
        ('defective', 'Defective'),
        ('wrong_item', 'Wrong item'),
        ('not_as_described', 'Not as described'),
        ('changed_mind', 'Changed mind'),
        ('damaged_in_transit', 'Damaged in transit'),
        ('withdrawal', 'Withdrawal from the contract'),
        ('other', 'Other'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(
        'orders.Order',
        on_delete=models.CASCADE,
        related_name='return_requests',
    )
    rma_number = models.CharField(max_length=32, unique=True, blank=True)
    state = models.CharField(
        max_length=12, choices=STATE_CHOICES, default='requested', db_index=True
    )
    reason = models.CharField(max_length=25, choices=REASON_CHOICES, default='other')
    customer_note = models.TextField(blank=True)
    staff_note = models.TextField(blank=True)
    items = models.JSONField(
        default=list,
        help_text='List of {order_item_id, quantity} for items being returned.',
    )
    refund_amount = MoneyField(
        max_digits=14,
        decimal_places=2,
        default_currency='USD',
        null=True,
        blank=True,
        help_text='Computed at approval time; used by RefundService.',
    )
    refund = models.ForeignKey(
        'orders.Refund',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='returns',
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='requested_returns',
    )
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='decided_returns',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['order', 'state']),
        ]

    def __str__(self) -> str:
        return f'RMA {self.rma_number or self.id} ({self.state})'

    def save(self, *args, **kwargs):
        if not self.rma_number:
            # RMA-YYMMDDxxxx — short and human-readable
            self.rma_number = f'RMA-{timezone.now().strftime("%y%m%d")}{str(self.id)[:6].upper()}'
        super().save(*args, **kwargs)


#: How a refund is paid back: '' through the order's payment method (the
#: gateway refunds it), 'store_credit' into the customer's store credit,
#: 'external' already paid back outside the store (cash, a bank transfer).
SETTLE_CHOICES = ('', 'store_credit', 'external')
#: A refund identical to one made this recently is the same request arriving
#: twice (a double click, a retried call), not a second refund.
RETRY_WINDOW = timedelta(minutes=2)
#: The payment statuses of an order whose money was taken: the two a refund moves.
_PAID_BACK_FROM = ('paid', 'partially_refunded')


def sync_payment_status(order) -> str:
    """Set a paid order's ``payment_status`` from the refunds processed on it:
    ``partially_refunded`` once some of its total went back, ``refunded`` once
    all of it did. An order nobody paid keeps its status. Called on
    PAYMENT_REFUNDED; nothing wrote either status before v0.238.4."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    with transaction.atomic():
        row = (
            Order.objects.select_for_update()
            .filter(pk=order.pk)
            .values_list('payment_status', 'total')
            .first()
        )
        if row is None:
            return ''
        stored, total = row[0], Decimal(str(row[1] or 0))
        if stored not in _PAID_BACK_FROM or total <= 0:
            return stored
        back = sum(
            (Decimal(r.amount.amount) for r in order.refunds.filter(is_processed=True)),
            Decimal('0'),
        )
        if back <= 0:
            return stored
        new = 'refunded' if back >= total else 'partially_refunded'
        if new != stored:
            # update(), not save(): the caller's copy of the order may be stale.
            Order.objects.filter(pk=order.pk).update(payment_status=new, updated_at=timezone.now())
        order.payment_status = new
        return new


OFFLINE_REFUND_DEFAULTS = ('later', 'store_credit', 'external')


def _refuse_uncharged(order) -> None:
    """A card held, not taken (payments' capture_mode), or a hold given back:
    nothing was charged, so nothing can be paid back."""
    if order.payment_status == 'authorized':
        raise ValueError(
            f'Order {order.order_number} is only authorized, not charged yet: charge it '
            'first, or cancel the order to release the held payment.'
        )
    if order.payment_status == 'released':
        raise ValueError(
            f'Order {order.order_number} was never charged: its held payment was given back.'
        )


def default_settle(order) -> str:
    """How the refund form pays a refund of this order back unless staff choose
    otherwise: through the payment method, except for an order paid offline
    (cash on delivery, bank transfer), where orders' ``offline_refund_default``
    decides ('later' leaves it to settle by hand). A guest has no store credit."""
    from plugins.installed.orders.offline import is_offline  # noqa: PLC0415
    from plugins.registry import app_registry  # noqa: PLC0415

    if not is_offline(order):
        return ''
    plugin = app_registry.get('orders')
    try:
        mode = plugin.get_config_value('offline_refund_default', 'later') if plugin else 'later'
    except Exception:  # noqa: BLE001 — a config problem keeps the default
        mode = 'later'
    if mode == 'store_credit' and not getattr(order, 'customer_id', None):
        return ''
    return mode if mode in ('store_credit', 'external') else ''


class RefundService:
    """Process refunds against the underlying payment provider."""

    @classmethod
    @transaction.atomic
    def process(
        cls,
        *,
        order,
        amount: Money,
        reason: str = 'customer_request',
        notes: str = '',
        actor=None,
        settle: str = '',
    ) -> Refund:  # noqa: F821
        """Create a Refund row and call the provider. Idempotent on
        ``(order, amount, reason)`` — retries reuse the same Refund row
        (which carries a deterministic Stripe idempotency_key) so the
        provider can never be billed twice.

        ``settle`` (SETTLE_CHOICES) pays it back another way, with no gateway
        call: 'store_credit' adds it to the customer's store credit, 'external'
        records it as already paid back. Either way the refund is processed and
        PAYMENT_REFUNDED fires."""
        from plugins.installed.orders.models import Order, Refund

        if settle not in SETTLE_CHOICES:
            raise ValueError(f'Unknown way to pay a refund back: {settle!r}.')
        if settle == 'store_credit' and not order.customer_id:
            raise ValueError(
                f'Order {order.order_number} was placed by a guest, who has no store credit.'
            )

        # Lock the order first. Without it two concurrent requests (a
        # double-clicked "Refund") both find no matching row below and both
        # create one, and the dedup and the over-refund cap each see only
        # their own transaction.
        locked = Order.objects.select_for_update().filter(pk=order.pk).first()
        if locked is not None:
            _refuse_uncharged(locked)

        # Guard against over-refunding: the sum of already-processed refunds
        # plus this one must not exceed what was charged (order.total). The
        # dashboard form enforces this, but the returns portal / agent / MCP
        # paths reach process() directly and used to bypass any cap.
        already = sum(
            (r.amount.amount for r in order.refunds.filter(is_processed=True)),
            Decimal('0'),
        )
        ceiling = Decimal(order.total.amount)
        if already + Decimal(amount.amount) > ceiling:
            remaining = ceiling - already
            raise ValueError(
                f'Refund of {amount} exceeds the remaining refundable balance '
                f'({remaining} {amount.currency}) on order {order.order_number}.'
            )

        # Dedup regardless of `is_processed` — if a previous attempt
        # crashed mid-flight it'll be a row with `is_processed=False`,
        # and we want to RESUME it, not create a sibling.
        #
        # `notes` is part of the key so two genuinely-DISTINCT refunds of the
        # same value don't collide and silently move no money (deep-debug #8):
        # the returns flow stamps a unique `notes=f'RMA {rma_number}'` per RMA
        # (rma_number is unique), so two equal-priced returns resolve to two
        # refunds. A true retry passes identical (order, amount, reason, notes)
        # and still resumes the same row. Callers wanting guaranteed idempotency
        # for equal-value goodwill refunds should pass a distinguishing `notes`.
        same = Refund.objects.select_for_update().filter(
            order=order, amount=amount, reason=reason, notes=notes
        )
        refund = same.filter(is_processed=False).first()
        if refund is None:
            # An identical refund made a moment ago is this request again (a
            # double click). An older one is another refund of the same amount:
            # it used to be returned as this one, so the second moved no money.
            recent = same.filter(
                is_processed=True, processed_at__gte=timezone.now() - RETRY_WINDOW
            ).first()
            if recent is not None:
                recent.repeated = True
                return recent
            refund = Refund.objects.create(
                order=order,
                amount=amount,
                reason=reason,
                notes=notes,
            )
            order.log_event(
                'REFUND_CREATED', message=f'{refund.amount} — {refund.get_reason_display()}'
            )

        if settle:
            return cls._settle_without_gateway(refund, order, settle, actor)

        # Drive the ACTUAL provider refund through the payments plugin — the
        # same 'refund.requested' path the dashboard uses. This used to call a
        # broken inline `_provider_refund` that filtered payments by statuses
        # the model never uses and read a `stripe_charge_id` nothing writes, so
        # it always short-circuited to success-without-a-call: the customer got
        # a "refunded" email while zero money moved. The payments handler now
        # marks is_processed on gateway success and fires PAYMENT_REFUNDED (the
        # refund email / affiliate clawback / conversion pixel) — exactly once,
        # only when money actually moved.
        hook_registry.fire('refund.requested', refund=refund, actor=actor)
        refund.refresh_from_db()
        # The gateway's handler worked on its own copy of the order.
        order.payment_status = (
            Order.objects.filter(pk=order.pk).values_list('payment_status', flat=True).first()
            or order.payment_status
        )
        if not refund.is_processed:
            logger.warning(
                'orders: refund %s recorded but no gateway refund completed '
                '(COD/manual order, or gateway failure) — left for reconciliation',
                refund.id,
            )
            # Cash on delivery and bank transfer are paid back by hand on purpose: no
            # provider refused anything (the home page keeps listing what is owed).
            if not is_offline(order):
                tell_staff(
                    'orders.refund_failed',
                    f'Refund not paid back: order #{order.order_number}',
                    f'{refund.amount} is recorded as a refund, but the payment provider did not '
                    'pay it back. Try again from the order, or pay it back yourself.',
                    url=f'/dashboard/orders/{order.order_number}/',
                    subject=f'refund:{refund.pk}',
                )
        return refund

    @classmethod
    def _settle_without_gateway(cls, refund, order, settle: str, actor=None):
        """Pay a refund back as store credit or record it as paid back
        outside the store (``process(settle=…)``), inside its transaction."""
        from plugins.installed.orders import store_credit  # noqa: PLC0415

        if settle == 'store_credit':
            staff = actor if getattr(actor, 'is_authenticated', False) else None
            store_credit.issue(
                order.customer,
                amount=refund.amount,
                # Its own reference: recredit_refund (':r:') returns the credit
                # SPENT on the order; this is the refund itself.
                reference=f'{order.order_number}:refund-credit:{refund.pk}',
                note=f'Refund of order #{order.order_number}',
                created_by=staff,
            )
            order.log_event(
                'REFUND_STORE_CREDIT',
                message=f"{refund.amount} added to the customer's store credit",
            )
        else:
            order.log_event(
                'REFUND_RECORDED', message=f'{refund.amount} — paid back outside the store'
            )
        refund.is_processed = True
        refund.processed_at = timezone.now()
        refund.save(update_fields=['is_processed', 'processed_at'])
        hook_registry.fire(
            MorpheusEvents.PAYMENT_REFUNDED,
            refund=refund,
            order=order,
            amount=refund.amount,
            settled_as=settle,
        )
        return refund

    @classmethod
    @transaction.atomic
    def record_external(cls, *, order, reason: str = 'other', notes: str = '', actor=None):
        """Record a refund already made outside Morpheus (in the gateway's own
        dashboard, in cash) for whatever is left of the order total.

        No gateway is called. The refund is stored as processed and
        PAYMENT_REFUNDED fires, so gift cards, points and store credit spent on
        the order are re-credited and the refund email goes out, as for a refund
        made here; then the order moves to ``refunded`` (a cancelled one stays
        cancelled). ValueError when nothing is left to refund.
        """
        from plugins.installed.orders.models import Order, Refund

        locked = Order.objects.select_for_update().get(pk=order.pk)
        _refuse_uncharged(locked)
        already = sum(
            (r.amount.amount for r in locked.refunds.filter(is_processed=True)),
            Decimal('0'),
        )
        remaining = Decimal(locked.total.amount) - already
        if remaining <= 0:
            raise ValueError(f'Order {locked.order_number} has nothing left to refund.')
        refund = Refund.objects.create(
            order=locked,
            amount=Money(remaining, locked.total.currency),
            reason=reason,
            notes=notes or 'Refunded outside the store',
            is_processed=True,
            processed_at=timezone.now(),
        )
        locked.log_event('REFUND_RECORDED', message=f'{refund.amount} — {refund.notes}')
        hook_registry.fire(
            MorpheusEvents.PAYMENT_REFUNDED,
            refund=refund,
            order=locked,
            amount=refund.amount,
            settled_as='external',
        )
        # A cancelled order stays cancelled: the refund is recorded on it.
        if locked.status not in ('refunded', 'cancelled'):
            locked.mark_refunded(reason=refund.notes)
            locked.save()
        return refund


class ReturnService:
    """Lifecycle of a `ReturnRequest`."""

    @classmethod
    def create_request(
        cls,
        *,
        order,
        items: list[dict],
        reason: str = 'other',
        customer_note: str = '',
        requested_by=None,
        window_days: int | None = None,
    ) -> ReturnRequest:
        """Record a return. A customer's request passes ``window_days``: it is then
        checked against ``orders.returns.returnable_lines`` with the order locked, so
        two tabs cannot both return the last unit. Staff and withdrawals pass None."""
        if window_days is None:
            rr = ReturnRequest.objects.create(
                order=order,
                reason=reason,
                items=items,
                customer_note=customer_note,
                requested_by=requested_by,
            )
        else:
            from plugins.installed.orders.models import Order  # noqa: PLC0415
            from plugins.installed.orders.returns import check_request  # noqa: PLC0415

            with transaction.atomic():
                locked = Order.objects.select_for_update().get(pk=order.pk)
                check_request(locked, items, window_days=window_days)
                rr = ReturnRequest.objects.create(
                    order=locked,
                    reason=reason,
                    items=items,
                    customer_note=customer_note,
                    requested_by=requested_by,
                )
        hook_registry.fire('return.requested', return_request=rr, order=order)
        # Fan-out to the staff notifications center so the dashboard bell
        # shows it on the next page load. Optional plugin — fail-soft.
        try:
            from plugins.installed.notifications_center.services import notify_all_staff

            # Its own savepoint: a failed insert caught here would otherwise abort
            # a caller's transaction on Postgres (orders.withdrawal holds one).
            with transaction.atomic():
                notify_all_staff(
                    kind='returns.requested',
                    title=f'Return requested — {rr.rma_number}',
                    body=f'Order #{order.order_number} · reason: {rr.get_reason_display()}',
                    action_url=f'/dashboard/returns/{rr.id}/',
                    icon='undo-2',
                )
        except Exception:  # noqa: BLE001, S110
            pass
        return rr

    @classmethod
    def approve(
        cls, rr: ReturnRequest, *, decided_by=None, refund_amount: Money | None = None
    ) -> ReturnRequest:
        if rr.state != 'requested':
            raise ValueError(f'Cannot approve from state {rr.state}')
        if refund_amount is None:
            refund_amount = cls._compute_refund(rr)
        rr.state = 'approved'
        rr.decided_by = decided_by
        rr.refund_amount = refund_amount
        rr.save(
            update_fields=[
                'state',
                'decided_by',
                'refund_amount',
                'refund_amount_currency',
                'updated_at',
            ]
        )
        hook_registry.fire('return.approved', return_request=rr)
        return rr

    @classmethod
    def reject(cls, rr: ReturnRequest, *, decided_by=None, staff_note: str = '') -> ReturnRequest:
        if rr.state != 'requested':
            raise ValueError(f'Cannot reject from state {rr.state}')
        rr.state = 'rejected'
        rr.decided_by = decided_by
        rr.staff_note = staff_note
        rr.save(update_fields=['state', 'decided_by', 'staff_note', 'updated_at'])
        hook_registry.fire('return.rejected', return_request=rr)
        return rr

    @classmethod
    def mark_received_and_refund(
        cls,
        rr: ReturnRequest,
        *,
        actor=None,
        as_store_credit: bool = False,
    ) -> ReturnRequest:
        """Close out a return as a refund or store credit (``close``)."""
        return cls.close(rr, outcome='store_credit' if as_store_credit else 'refund', actor=actor)

    @classmethod
    @transaction.atomic
    def close(
        cls,
        rr: ReturnRequest,
        *,
        outcome: str,
        actor=None,
        exchange: list | None = None,
        fee: Money | None = None,
    ) -> ReturnRequest:
        """Close a return once its goods are received (C4, v0.188.0).

        ``outcome`` is ``'refund'`` (through the order's payment), ``'store_credit'``
        or ``'exchange'`` (``exchange`` names the editions; see ``orders/exchange.py``).
        ``fee`` is the return or exchange fee: it comes off what is paid back and never
        makes it negative; an exchange takes it off the difference first, and the rest
        goes on the exchange order. An exchange line that cannot be made is refunded,
        and when none can be, the return closes as a refund without the fee.

        Locks the row, so two staff members closing at once cannot both refund:
        the second waits, then sees ``refunded`` and is refused. Fires
        ``return.refunded`` once, with the outcome, the exchange order and the lines
        not made.
        """

        if outcome not in ('refund', 'store_credit', 'exchange'):
            raise ValueError(f'Unknown outcome {outcome}')
        rr = ReturnRequest.objects.select_for_update().select_related('order').get(pk=rr.pk)
        if rr.state not in ('approved', 'received'):
            raise ValueError(f'Cannot refund from state {rr.state}')
        if rr.state == 'approved':
            rr.state = 'received'
            rr.save(update_fields=['state', 'updated_at'])
        amount = rr.refund_amount
        if amount is None or amount.amount <= 0:
            amount = cls._compute_refund(rr)
        # Until v0.211.0 an approval saved the amount without its currency, so a return
        # approved then reads as USD: what is paid back is always the order's currency.
        currency = str(rr.order.total.currency)
        amount = Money(amount.amount, currency)
        fee = fee if fee is not None else Money(0, currency)

        exchange_order, unmade = None, []
        if outcome == 'exchange':
            outcome, exchange_order, unmade, amount, fee = cls._exchange(rr, exchange, fee, amount)
        owed = Money(max(Decimal('0'), Decimal(amount.amount) - Decimal(fee.amount)), currency)

        refund, credit = None, None
        if outcome == 'store_credit':
            from plugins.installed.orders import store_credit  # noqa: PLC0415
            from plugins.installed.orders.cancellation import refundable  # noqa: PLC0415

            # Credit has no gateway to refuse it: never more than is left of the order.
            owed = min(owed, refundable(rr.order))
            customer = rr.order.customer
            if customer is None:
                raise ValueError('Cannot issue store credit on a guest order; do a money refund.')
            if owed.amount > 0:
                store_credit.issue(
                    customer,
                    amount=owed,
                    reference=str(rr.id),
                    note=f'Store credit from return {rr.rma_number}',
                    created_by=actor,
                )
                credit = owed
        elif owed.amount > 0:
            refund = RefundService.process(
                order=rr.order,
                amount=owed,
                reason='customer_request',
                notes=f'RMA {rr.rma_number}',
                actor=actor,
            )
        rr.refund = refund
        rr.state = 'refunded'
        rr.save(update_fields=['refund', 'state', 'updated_at'])
        hook_registry.fire(
            'return.refunded',
            return_request=rr,
            refund=refund,
            store_credit=credit,
            outcome=outcome,
            exchange_order=exchange_order,
            # Plain dicts, so the event's webhook payload can carry them.
            unmade=[asdict(line) for line in unmade],
        )
        return rr

    @staticmethod
    def _exchange(rr, exchange, fee: Money, amount: Money):
        """Make the exchange: (outcome, exchange order, lines not made, amount to pay
        back, fee still to take off it)."""
        from plugins.installed.orders.exchange import (  # noqa: PLC0415
            make_exchange,
            paid_unit_price,
        )

        currency = str(amount.currency)
        order, unmade, back = make_exchange(rr, list(exchange or []), fee=fee)
        if order is None:
            return 'refund', None, list(exchange or []), amount, Money(0, currency)
        items = {str(i.pk): i for i in rr.order.items.all()}
        value = Decimal(back.amount)
        for line in unmade:
            item = items.get(str(line.order_item_id))
            if item is not None:
                value += Decimal(paid_unit_price(item).amount) * int(line.quantity or 0)
        # make_exchange already took the fee off the difference.
        return (
            'exchange',
            order,
            unmade,
            Money(min(value, Decimal(amount.amount)), currency),
            Money(0, currency),
        )

    @staticmethod
    def _compute_refund(rr: ReturnRequest) -> Money:
        from plugins.installed.orders.models import OrderItem

        order = rr.order
        items_by_id = {str(it.id): it for it in OrderItem.objects.filter(order=order)}
        currency = str(order.total.currency)
        gross = Decimal('0')
        for entry in rr.items or []:
            oi = items_by_id.get(str(entry.get('order_item_id', '')))
            if not oi:
                continue
            qty = min(int(entry.get('quantity', 0) or 0), oi.quantity)
            currency = str(oi.unit_price.currency)
            gross += Decimal(oi.unit_price.amount) * qty

        # OrderItem stores only the pre-discount list price, but coupon /
        # gift-card / loyalty discounts live on Order.discount_total. Summing
        # line prices over-refunds every discounted order — store credit is
        # over-issued and a full money refund is blocked by the over-refund
        # ceiling in process(). Prorate the order-level discount onto the
        # returned lines by their share of the subtotal.
        subtotal = Decimal(order.subtotal.amount)
        discount = Decimal(order.discount_total.amount)
        if subtotal > 0 and discount > 0:
            gross -= discount * (gross / subtotal)

        # Tax added on top of the prices (Order.tax_total; tax inside the prices
        # is not in it) comes back with the goods it was charged on. The order
        # keeps no tax per line, so the goods' share is what was paid for them
        # over everything taxed, after the discount and with shipping: shipping
        # is not paid back, so neither is its tax. Where shipping is not taxed,
        # or part of the discount was a gift card, this pays back slightly less
        # tax, never more.
        tax = Decimal(order.tax_total.amount)
        taxed = max(subtotal - discount, Decimal('0')) + Decimal(order.shipping_total.amount)
        if tax > 0 and taxed > 0 and gross > 0:
            gross += tax * (gross / taxed)

        # Safety ceiling: never exceed what's still refundable on the order
        # (order.total − already-processed refunds), regardless of proration
        # rounding. This also bounds the store-credit branch, which applies no
        # ceiling of its own.
        already = sum(
            (r.amount.amount for r in order.refunds.filter(is_processed=True)),
            Decimal('0'),
        )
        remaining = Decimal(order.total.amount) - already
        refundable = min(gross, remaining)
        if refundable < 0:
            refundable = Decimal('0')
        return Money(refundable.quantize(Decimal('0.01')), currency)
