"""Placing an order nobody checked out: a converted draft, an accepted quote.

The prices were agreed with the customer, so nothing is priced again. Everything else
every order gets still happens: the sale-country rule, the stock reservation inside
the caller's transaction (a short raises and rolls it back), the hold that keeps the
order out of the unpaid-order sweep, and ORDER_PLACED.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from django.db import transaction


class Line(NamedTuple):
    product: Any
    variant: Any
    product_name: str
    sku: str
    unit_price: Any
    quantity: int


@transaction.atomic
def place_order(  # noqa: PLR0913 — one order's parts, each named
    *,
    customer,
    email: str,
    lines: list[Line],
    subtotal,
    tax_total,
    shipping_total,
    discount_total,
    total,
    shipping_address: dict,
    billing_address: dict,
    source: str,
    channel=None,
    note: str = '',
    metadata: dict | None = None,
):
    """The placed order. Raises what the stock reservation or the sale-country rule raises."""
    from core.hooks import MorpheusEvents, hook_registry
    from plugins.installed.orders.models import Order, OrderItem
    from plugins.installed.orders.payment_deadline import hold_for_payment
    from plugins.installed.orders.services import check_sale_countries

    check_sale_countries(lines, shipping_address=shipping_address, billing_address=billing_address)
    order = Order.objects.create(
        customer=customer,
        email=email or getattr(customer, 'email', '') or '',
        channel=channel,
        subtotal=subtotal,
        tax_total=tax_total,
        shipping_total=shipping_total,
        discount_total=discount_total,
        total=total,
        shipping_address=shipping_address,
        billing_address=billing_address,
        customer_notes=note,
        source=source,
        metadata=metadata or {},
    )
    for line in lines:
        OrderItem.objects.create(
            order=order,
            variant=line.variant,
            product=line.product,
            product_name=line.product_name,
            sku=line.sku,
            unit_price=line.unit_price,
            quantity=line.quantity,
            total_price=line.unit_price * line.quantity,
        )
    # Short stock raises and rolls the order back (InsufficientStockError).
    hook_registry.filter(
        MorpheusEvents.ORDER_RESERVE_STOCK, value=0, order=order, raise_errors=True
    )
    # Paid later (by link, by phone, by hand): keep it out of the unpaid-order
    # sweep, which cancelled every converted draft after an hour.
    hold_for_payment(order, reason=source)
    hook_registry.fire(MorpheusEvents.ORDER_PLACED, order=order)
    return order
