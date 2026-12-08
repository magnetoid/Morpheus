"""Draft-order services — recalc + convert-to-order."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from django.db import transaction

logger = logging.getLogger('morpheus.draft_orders')


def recalc(draft) -> None:
    """Recompute subtotal/total from the draft's lines."""
    from djmoney.money import Money

    currency = str(getattr(draft.subtotal, 'currency', 'USD'))
    subtotal = Decimal('0')
    for line in draft.lines.all():
        try:
            subtotal += Decimal(str(line.unit_price.amount)) * Decimal(line.quantity)
        except Exception:  # noqa: BLE001, S112
            continue
    draft.subtotal = Money(subtotal, currency)
    draft.total = Money(
        subtotal
        + Decimal(str(getattr(draft.tax_total, 'amount', 0)))
        + Decimal(str(getattr(draft.shipping_total, 'amount', 0)))
        - Decimal(str(getattr(draft.discount_total, 'amount', 0))),
        currency,
    )
    draft.save(update_fields=['subtotal', 'total', 'updated_at'])


@transaction.atomic
def convert_to_order(draft) -> Any:
    """Spawn a real `orders.Order` from this draft. Returns the new Order.

    Keeps the staff-entered prices (a draft is a custom quote, so it does not go
    through the cart's price seam), but runs the two steps every other order
    gets: the fail-closed stock reservation inside this transaction, and
    ORDER_PLACED — which is what sends the confirmation and feeds fraud checks,
    affiliates, CRM and analytics. Both were skipped before.
    """
    from morpheus.core import MorpheusEvents, hook_registry
    from plugins.installed.orders.models import Order, OrderItem
    from plugins.installed.orders.payment_deadline import hold_for_payment
    from plugins.installed.orders.services import check_sale_countries

    # Lock the draft so two clicks on "Convert" can't make two orders.
    draft = type(draft).objects.select_for_update().get(pk=draft.pk)
    if draft.status == 'converted' and draft.converted_order_id:
        return Order.objects.get(pk=draft.converted_order_id)
    if draft.status == 'cancelled':
        raise ValueError('This draft is cancelled.')
    # A book's rule decides where it may be sold; the draft's address is where it goes.
    check_sale_countries(
        list(draft.lines.select_related('variant__product')),
        shipping_address=draft.shipping_address,
        billing_address=draft.billing_address,
    )

    order = Order.objects.create(
        customer=draft.customer,
        email=draft.customer_email or (draft.customer.email if draft.customer else ''),
        channel=draft.channel,
        subtotal=draft.subtotal,
        tax_total=draft.tax_total,
        shipping_total=draft.shipping_total,
        discount_total=draft.discount_total,
        total=draft.total,
        shipping_address=draft.shipping_address,
        billing_address=draft.billing_address,
        customer_notes=draft.note,
        source='draft',
    )
    for line in draft.lines.all():
        OrderItem.objects.create(
            order=order,
            variant=line.variant,
            product=getattr(line.variant, 'product', None) if line.variant else None,
            product_name=line.product_name,
            sku=line.sku,
            unit_price=line.unit_price,
            quantity=line.quantity,
            total_price=line.unit_price * line.quantity,
        )
    # Short stock raises and rolls the conversion back (InsufficientStockError).
    hook_registry.filter(
        MorpheusEvents.ORDER_RESERVE_STOCK, value=0, order=order, raise_errors=True
    )
    # Paid later (by link, by phone, by hand): keep it out of the unpaid-order
    # sweep, which cancelled every converted draft after an hour.
    hold_for_payment(order, reason='draft')
    draft.status = 'converted'
    draft.converted_order_id = str(order.id)
    draft.save(update_fields=['status', 'converted_order_id', 'updated_at'])
    hook_registry.fire(MorpheusEvents.ORDER_PLACED, order=order)
    return order


def create_draft(*, customer=None, email: str = '', note: str = ''):
    """A new, empty draft in the store's currency."""
    from djmoney.money import Money

    from core.pricing import store_currency
    from plugins.installed.draft_orders.models import DraftOrder

    nothing = Money(0, store_currency())
    return DraftOrder.objects.create(
        customer=customer,
        customer_email=email or (customer.email if customer else ''),
        note=note,
        subtotal=nothing,
        discount_total=nothing,
        tax_total=nothing,
        shipping_total=nothing,
        total=nothing,
    )


def _open(draft):
    """The draft, locked (inside the caller's transaction). ValueError once closed."""
    draft = type(draft).objects.select_for_update().get(pk=draft.pk)
    if draft.status in ('converted', 'cancelled'):
        raise ValueError('This draft is locked and cannot be edited.')
    return draft


@transaction.atomic
def add_line(draft, *, variant=None, name='', sku='', unit_price=None, quantity=1):
    """Add a line at ``unit_price``, else the variant's own price. ValueError, changing
    nothing, when it names nothing or its price or quantity is no number to charge."""
    from djmoney.money import Money

    from plugins.installed.draft_orders.models import DraftOrderLine

    draft = _open(draft)
    currency = str(draft.subtotal.currency)
    if variant is not None:
        name = name or variant.product.name + (f' — {variant.name}' if variant.name else '')
        sku = sku or variant.sku or ''
        if unit_price is None and variant.effective_price is not None:
            if str(variant.effective_price.currency) != currency:
                raise ValueError(f'This product is not priced in {currency}: enter its price.')
            unit_price = variant.effective_price.amount
    if not name:
        raise ValueError('Pick a variant or enter a product name.')
    try:
        price, quantity = Decimal(str(unit_price or 0)), int(quantity)
    except (ArithmeticError, TypeError, ValueError):
        raise ValueError('Invalid price or quantity.') from None
    if not price.is_finite() or price < 0 or price >= 10**10 or not 1 <= quantity <= 100_000:
        raise ValueError('Invalid price or quantity.')
    line = DraftOrderLine.objects.create(
        draft=draft,
        variant=variant,
        product_name=name[:255],
        sku=sku[:64],
        unit_price=Money(price.quantize(Decimal('0.01')), currency),
        quantity=quantity,
    )
    recalc(draft)
    return line


@transaction.atomic
def remove_line(draft, line) -> None:
    draft = _open(draft)
    line.delete()
    recalc(draft)


@transaction.atomic
def cancel_draft(draft) -> None:
    draft = _open(draft)
    draft.status = 'cancelled'
    draft.save(update_fields=['status', 'updated_at'])


def set_country(draft, raw) -> str:
    """Keep where a draft goes: a book sold only in some countries cannot become an
    order without it. Raises ValueError, changing nothing, when it is no country or
    the draft is closed."""
    from core.utils.countries import country_choices, normalise_country

    if draft.status in ('converted', 'cancelled'):
        raise ValueError('This draft is locked and cannot be edited.')
    code = normalise_country(raw)
    if code not in dict(country_choices('en')):
        raise ValueError('Choose a country.')
    draft.shipping_address = {**(draft.shipping_address or {}), 'country': code}
    draft.save(update_fields=['shipping_address', 'updated_at'])
    return code


class PaymentLinkError(Exception):
    """The payment link could not be sent; the message says why, for staff."""


def converted_order(draft):
    """The order a converted draft became, or None."""
    from plugins.installed.orders.models import Order

    if not draft.converted_order_id:
        return None
    return Order.objects.filter(pk=draft.converted_order_id).first()


def send_payment_link(draft):
    """Email the customer a link to pay ``draft``: an open draft is converted to
    an order first (at the draft's prices), a converted one reuses its order.
    Returns the order; raises PaymentLinkError, changing nothing, when there is
    no email address, no line, or the order cannot be paid."""
    from plugins.installed.payments import pay_link

    if draft.status == 'cancelled':
        raise PaymentLinkError('This draft is cancelled.')
    order = converted_order(draft)
    if order is None:
        if not draft.lines.exists():
            raise PaymentLinkError('Add at least one line first.')
        if not (draft.customer_email or getattr(draft.customer, 'email', '')):
            raise PaymentLinkError("Add the customer's email address first.")
        recalc(draft)
        if draft.total.amount <= 0:
            raise PaymentLinkError('This draft has nothing to pay.')
        order = convert_to_order(draft)
    sent, reason = pay_link.send(order, kind='link')
    if not sent:
        raise PaymentLinkError(reason)
    return order
