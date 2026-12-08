"""What the store owes each vendor (v0.210.0).

Every change of a vendor's balance is a ``VendorLedgerEntry``, and the account's
``accrued_balance`` is their sum. A share of an order is not credited and debited
event by event: ``sync_order`` works out what is owed for it now (nothing until the
order is paid, its net less what was paid back, nothing once it is cancelled) and
writes the difference. An event that arrives twice, late, or never therefore cannot
leave the balance wrong for good; ``recheck`` does it for every order.
"""

from __future__ import annotations

import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from djmoney.money import Money

logger = logging.getLogger('morpheus.marketplace')

PAID = ('paid', 'partially_refunded')
VOID = ('cancelled', 'refunded')
CENT = Decimal('0.01')


def _total(rows) -> Decimal:
    total = rows.aggregate(t=Sum('amount'))['t']
    return Decimal(getattr(total, 'amount', total) or 0)


def locked_account(vendor):
    """The vendor's account, locked: call inside a transaction."""
    from plugins.installed.marketplace.models import VendorPayoutAccount

    acct, _ = VendorPayoutAccount.objects.get_or_create(vendor=vendor, defaults={'method': 'unset'})
    return VendorPayoutAccount.objects.select_for_update().get(pk=acct.pk)


def post(acct, amount: Money, *, kind: str, note: str, vendor_order=None) -> bool:
    """Add one entry to a locked account. False, changing nothing, in another currency."""
    from plugins.installed.marketplace.models import VendorLedgerEntry

    currency = str(amount.currency)
    if str(acct.accrued_balance.currency) != currency:
        # A new account is in the column's default currency; its first money sets it.
        if acct.accrued_balance.amount or acct.entries.exists():
            logger.error(
                'marketplace: %s not recorded for %s, whose balance is in %s (%s)',
                amount, acct.vendor, acct.accrued_balance.currency, note,
            )  # fmt: skip
            return False
        acct.accrued_balance = Money(0, currency)
    VendorLedgerEntry.objects.create(
        account=acct, vendor_order=vendor_order, kind=kind, amount=amount, note=note[:200]
    )
    acct.accrued_balance += amount
    acct.save(update_fields=['accrued_balance', 'accrued_balance_currency', 'updated_at'])
    return True


def _paid_back(order) -> list[tuple[Decimal, dict | None]]:
    """What the customer was paid back: ``(amount, returned units per line)``, the
    units None for a refund of the order as a whole."""
    from plugins.installed.orders.models import StoreCreditTxn

    out, from_returns = [], set()
    for rr in order.return_requests.filter(state='refunded').select_related('refund'):
        units = {str(i.get('order_item_id')): int(i.get('quantity') or 0) for i in rr.items}
        if rr.refund is not None:
            from_returns.add(rr.refund_id)
            if rr.refund.is_processed:
                out.append((rr.refund.amount.amount, units))
            continue
        credit = StoreCreditTxn.objects.filter(kind='credit', reference=str(rr.pk)).first()
        if credit is not None:
            out.append((credit.amount.amount, units))
    for refund in order.refunds.filter(is_processed=True):
        if refund.pk not in from_returns:
            out.append((refund.amount.amount, None))
    return out


def _own_lines(vendor_order, items) -> set:
    """The order's lines this vendor sold, as the split recorded them. A share from
    before v0.210.0 recorded no line ids, so the products' vendor now stands in."""
    recorded = {
        str(row['order_item_id'])
        for row in vendor_order.items_snapshot or []
        if isinstance(row, dict) and row.get('order_item_id')
    }
    if recorded:
        return {i.pk for i in items if str(i.pk) in recorded}
    return {i.pk for i in items if i.product and i.product.vendor_id == vendor_order.vendor_id}


def _share_paid_back(vendor_order, order, items, paid_back) -> Decimal:
    """The part of this vendor's goods that was paid back, 0 to 1. A return is laid on
    the vendors whose goods came back; any other refund on everyone alike."""
    gross = Decimal(vendor_order.gross.amount)
    goods = sum((i.total_price.amount for i in items), Decimal('0'))
    total = Decimal(order.total.amount)
    if gross <= 0 or goods <= 0 or total <= 0:
        return Decimal('0')
    own_lines = _own_lines(vendor_order, items)
    share = Decimal('0')
    for amount, units in paid_back:
        if units is None:
            share += amount / total
            continue
        value = mine = Decimal('0')
        for item in items:
            part = item.unit_price.amount * min(units.get(str(item.pk), 0), item.quantity)
            value += part
            if item.pk in own_lines:
                mine += part
        if value <= 0:
            share += amount / total
            continue
        # A return pays back goods, so its measure is the order without delivery.
        paid_for_goods = total - Decimal(order.shipping_total.amount)
        own = (paid_for_goods if paid_for_goods > 0 else total) * gross / goods
        share += amount * mine / value / own
    return min(share, Decimal('1'))


def sync_order(order) -> None:
    """Bring every vendor's balance in line with the order as it is now.

    ``order`` is read as passed and as stored: ORDER_CANCELLED fires before the
    cancelled order is saved, and a caller's copy may be older than the row.
    """
    from plugins.installed.marketplace.models import VendorOrder
    from plugins.installed.orders.models import Order

    with transaction.atomic():
        # The order before any account, as a refund locks it: a payment and a cancel
        # arriving together take turns, and the second sees what the first did.
        stored = Order.objects.select_for_update().filter(pk=order.pk).first()
        if stored is None:
            return
        copies = (order, stored)
        paid = any(o.payment_status in PAID for o in copies)
        void = next((o.status for o in copies if o.status in VOID), '')
        slices = VendorOrder.objects.filter(parent_order=stored).select_related('vendor')
        items = list(stored.items.select_related('product'))
        paid_back = _paid_back(stored)
        for vendor_order in slices.order_by('vendor_id'):  # one lock order for everyone
            acct = locked_account(vendor_order.vendor)
            owed, why = Decimal(vendor_order.net.amount), 'paid'
            if not paid:
                owed, why = Decimal('0'), 'not paid'
            elif void or vendor_order.status in VOID:
                owed, why = Decimal('0'), void or vendor_order.status
            elif paid_back:
                part = _share_paid_back(vendor_order, stored, items, paid_back)
                owed, why = (owed * (1 - part)).quantize(CENT), 'refund'
            change = owed - _total(vendor_order.entries)
            if change:
                post(
                    acct,
                    Money(change, vendor_order.net.currency),
                    kind='order',
                    note=f'Order {stored.order_number} {why}',
                    vendor_order=vendor_order,
                )


def sync_safely(order) -> None:
    """``sync_order`` for a caller whose own work must go through whatever happens here."""
    try:
        sync_order(order)
    except Exception:  # noqa: BLE001 — a vendor's balance never blocks a payment or refund
        logger.error(
            'marketplace: balances not updated for order %s; "Recheck balances" on '
            'Payout accounts puts them right',
            order.pk,
            exc_info=True,
        )


def recheck() -> list[dict]:
    """Work every balance out again from the orders and the payouts; return what changed."""
    from plugins.installed.catalog.models import Vendor
    from plugins.installed.marketplace.models import (
        VendorLedgerEntry,
        VendorOrder,
        VendorPayout,
        VendorPayoutAccount,
    )
    from plugins.installed.orders.models import Order

    before = {a.vendor_id: a.accrued_balance for a in VendorPayoutAccount.objects.all()}
    ids = VendorOrder.objects.values_list('parent_order_id', flat=True).distinct()
    for order in Order.objects.filter(pk__in=list(ids)):
        sync_order(order)
    for vendor in Vendor.objects.filter(payout_account__isnull=False):
        with transaction.atomic():
            acct = locked_account(vendor)
            currency = str(acct.accrued_balance.currency)
            paid = _total(
                VendorPayout.objects.filter(vendor=vendor, status='paid', amount_currency=currency)
            )
            # What the orders earned less what was paid out; anything else in the
            # ledger (an old balance, migration 0005) is taken back out.
            owed = _total(acct.entries.filter(kind='order')) - paid
            stray = owed - _total(acct.entries)
            if stray:
                VendorLedgerEntry.objects.create(
                    account=acct,
                    kind='correction',
                    amount=Money(stray, currency),
                    note='Balance rechecked',
                )
            acct.accrued_balance = Money(owed, currency)
            acct.lifetime_paid = Money(paid, currency)
            acct.save(
                update_fields=[
                    'accrued_balance',
                    'accrued_balance_currency',
                    'lifetime_paid',
                    'lifetime_paid_currency',
                    'updated_at',
                ]
            )
    changed = []
    for acct in VendorPayoutAccount.objects.select_related('vendor').order_by('vendor__name'):
        was = before.get(acct.vendor_id)
        if acct.accrued_balance != was and (was is not None or acct.accrued_balance.amount):
            changed.append(
                {
                    'vendor': acct.vendor.name,
                    'was': str(was.amount) if was is not None else '0.00',
                    'now': str(acct.accrued_balance.amount),
                    'currency': str(acct.accrued_balance.currency),
                }
            )
    return changed
