"""
Marketplace services.

Splits a placed Order into per-vendor sub-orders, applies the vendor's
commission rate. What the vendor is owed for it is ``balances.py``.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.db import transaction
from djmoney.money import Money

from plugins.installed.marketplace import balances

logger = logging.getLogger('morpheus.marketplace')

# A payout in one of these states has been asked for and not yet settled.
OPEN_PAYOUT_STATUSES = ('pending', 'processing')


def default_commission_percent() -> Decimal:
    """Read the platform's default commission percent from plugin config."""
    try:
        from plugins.registry import app_registry  # noqa: PLC0415

        plugin = app_registry.get('marketplace')
        if plugin is not None:
            cfg = plugin.get_config() or {}
            raw = cfg.get('default_commission_percent', 15)
            return Decimal(str(raw))
    except Exception as exc:  # noqa: BLE001 — fall through to schema default
        logger.debug('marketplace: default commission lookup failed: %s', exc)
    return Decimal('15')


def commission_percent(vendor) -> Decimal:
    """Effective commission % for a vendor.

    Per-vendor override is stored as a `marketplace.commission_percent_override`
    metafield on the catalog.Vendor content type so we don't have to add a
    column to catalog (which would cross plugin boundaries). Falls back to
    the vendor's own ``commission_rate`` when it has one, then to the marketplace
    app's `default_commission_percent`.
    """
    try:
        from django.contrib.contenttypes.models import ContentType  # noqa: PLC0415

        from plugins.installed.metafields.models import Metafield  # noqa: PLC0415

        # Its own savepoint: without the metafields table the failed query would
        # abort the checkout's transaction on Postgres.
        with transaction.atomic():
            m = Metafield.objects.filter(
                content_type=ContentType.objects.get_for_model(type(vendor)),
                object_id=str(vendor.pk),
                namespace='marketplace',
                key='commission_percent_override',
            ).first()
        if m is not None and (m.value or '').strip():
            return Decimal(str(m.value))
    except Exception as exc:  # noqa: BLE001 — metafields may be disabled
        logger.debug('marketplace: commission override lookup failed: %s', exc)
    if vendor.commission_rate:
        return Decimal(vendor.commission_rate)
    return default_commission_percent()


@transaction.atomic
def split_order(order) -> list[VendorOrder]:  # noqa: F821
    """Create a VendorOrder for each vendor of the order's items, once.

    An order already split stays as it was: a product given to another vendor since
    then would otherwise be owed to both. The order is locked and the split is all or
    nothing, so a payment arriving meanwhile cannot find half of one.
    """
    from plugins.installed.marketplace.models import VendorOrder
    from plugins.installed.orders.models import Order

    Order.objects.select_for_update().filter(pk=order.pk).first()
    existing = list(VendorOrder.objects.filter(parent_order=order))
    if existing:
        return existing

    by_vendor: dict[str, list] = defaultdict(list)
    for item in order.items.select_related('product', 'product__vendor').all():
        vendor = item.product.vendor if item.product else None
        if vendor is None:
            continue
        by_vendor[str(vendor.id)].append(item)

    out: list[VendorOrder] = []
    for items in by_vendor.values():
        vendor = items[0].product.vendor
        currency = str(items[0].unit_price.currency)
        gross = sum((item.total_price.amount for item in items), Decimal('0'))
        commission_pct = commission_percent(vendor) / Decimal('100')
        commission = (gross * commission_pct).quantize(Decimal('0.01'))
        net = (gross - commission).quantize(Decimal('0.01'))
        out.append(
            VendorOrder.objects.create(
                parent_order=order,
                vendor=vendor,
                gross=Money(gross, currency),
                commission=Money(commission, currency),
                net=Money(net, currency),
                status='pending',
                items_snapshot=[
                    {
                        # Whose line it was when sold: balances.py reads it on a return.
                        'order_item_id': str(item.pk),
                        'sku': item.product.sku,
                        'name': item.product.name,
                        'quantity': item.quantity,
                        'unit_price': str(item.unit_price.amount),
                        'currency': currency,
                    }
                    for item in items
                ],
            )
        )
    return out


def request_vendor_payout(*, vendor, amount: Money, method: str = '') -> VendorPayout:  # noqa: F821
    from plugins.installed.marketplace.models import VendorPayout

    if amount.amount <= 0:
        raise ValueError('Payout amount must be positive')
    # The balance is only debited when a payout is marked paid, so a second
    # request while one is open would ask for the same money twice.
    with transaction.atomic():
        acct = balances.locked_account(vendor)
        if VendorPayout.objects.filter(vendor=vendor, status__in=OPEN_PAYOUT_STATUSES).exists():
            raise ValueError('A payout request is already being processed.')
        if amount.currency != acct.accrued_balance.currency:
            raise ValueError('Payout is not in the currency of the balance')
        if amount.amount > acct.accrued_balance.amount:
            raise ValueError('Payout exceeds accrued balance')
        return VendorPayout.objects.create(
            vendor=vendor,
            amount=amount,
            method=method or acct.method,
            status='pending',
        )


def set_payout_status(payout, status: str, *, external_reference: str = ''):
    """Move an open payout to processing, failed or paid; paid takes it off the balance.

    Both rows are locked, so two people marking one payout paid debit it once.
    ValueError when it is no longer open."""
    from django.utils import timezone

    from plugins.installed.marketplace.models import VendorPayout

    with transaction.atomic():
        acct = balances.locked_account(payout.vendor)
        payout = VendorPayout.objects.select_for_update().get(pk=payout.pk)
        if payout.status not in OPEN_PAYOUT_STATUSES:
            raise ValueError(f'This payout is already {payout.get_status_display().lower()}.')
        payout.status = status
        if status == 'paid':
            payout.external_reference = external_reference
            payout.paid_at = timezone.now()
            if not balances.post(
                acct, -payout.amount, kind='payout', note=f'Payout {external_reference}'.strip()
            ):
                raise ValueError('This payout is not in the currency of the balance.')
            if acct.lifetime_paid.currency != payout.amount.currency:
                if acct.lifetime_paid.amount:
                    raise ValueError('This payout is not in the currency of earlier ones.')
                acct.lifetime_paid = Money(0, payout.amount.currency)
            acct.lifetime_paid += payout.amount
            acct.save(update_fields=['lifetime_paid', 'lifetime_paid_currency', 'updated_at'])
        payout.save(update_fields=['status', 'external_reference', 'paid_at'])
    return payout


def mark_vendor_payout_paid(payout, *, external_reference: str = ''):
    return set_payout_status(payout, 'paid', external_reference=external_reference)


def set_commission(vendor, percent):
    """Give a vendor their own commission rate, or with None the store's default again.
    ValueError unless it is a number from 0 to 100."""
    from django.contrib.contenttypes.models import ContentType

    from plugins.installed.metafields.models import Metafield

    key = {
        'content_type': ContentType.objects.get_for_model(type(vendor)),
        'object_id': str(vendor.pk),
        'namespace': 'marketplace',
        'key': 'commission_percent_override',
    }
    if percent is None:
        Metafield.objects.filter(**key).delete()
        return None
    try:
        value = Decimal(str(percent).strip())
    except InvalidOperation:
        raise ValueError('Commission must be a number between 0 and 100.') from None
    if not value.is_finite() or not 0 <= value <= 100:
        raise ValueError('Commission must be a number between 0 and 100.')
    Metafield.objects.update_or_create(
        **key, defaults={'value': str(value), 'value_type': 'number'}
    )
    return value


@transaction.atomic
def decide_application(application, action: str):
    """``approve`` (makes the vendor, and returns it), ``reject`` or ``review``."""
    from django.utils import timezone
    from django.utils.text import slugify

    from plugins.installed.catalog.models import Vendor

    vendor = None
    if action == 'approve':
        vendor = Vendor.objects.filter(owner=application.user).first()
        if vendor is None:
            # The slug is unique, and 50 characters at most: a second shop of the same name gets its own.
            slug = slugify(application.business_name)[:41] or 'vendor'
            if Vendor.objects.filter(slug=slug).exists():
                slug = f'{slug}-{str(application.pk)[:8]}'
            vendor = Vendor.objects.create(
                name=application.business_name,
                slug=slug,
                description=application.description,
                owner=application.user,
                is_active=True,
            )
    application.status = {'approve': 'approved', 'reject': 'rejected', 'review': 'reviewing'}[
        action
    ]
    if action != 'review':
        application.decided_at = timezone.now()
    application.save(update_fields=['status', 'decided_at'])
    return vendor
