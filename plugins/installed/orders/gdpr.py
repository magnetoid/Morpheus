"""orders' slice of the GDPR export/erasure hooks (CUSTOMER_DATA_EXPORT /
CUSTOMER_ANONYMISE). Owned here so customers never imports orders models."""

from __future__ import annotations

import logging

COVERS = {'Order', 'Cart', 'WithdrawalNotice', 'ReturnRequest'}

# What an order's metadata holds about the person rather than the sale: the browser
# it came from, and what they wrote at checkout (a gift message).
_PERSONAL = {'visitor_id', 'ga', 'analytics', 'checkout_fields'}

logger = logging.getLogger('morpheus.orders.gdpr')


def on_customer_export(value, customer=None, **kwargs):
    """orders.json — Orders + items snapshot."""
    from plugins.installed.orders.models import Order, WithdrawalNotice  # noqa: PLC0415
    from plugins.installed.orders.refunds import ReturnRequest  # noqa: PLC0415

    orders = []
    qs = Order.objects.filter(customer=customer).prefetch_related('items')
    for o in qs:
        orders.append(
            {
                'order_number': o.order_number,
                'status': o.status,
                'payment_status': o.payment_status,
                'email': o.email,
                'subtotal': str(o.subtotal),
                'shipping_total': str(o.shipping_total),
                'tax_total': str(o.tax_total),
                'discount_total': str(o.discount_total),
                'total': str(o.total),
                'shipping_address': o.shipping_address,
                'billing_address': o.billing_address,
                'coupon_code': o.coupon_code,
                'shipping_method': o.shipping_method,
                'tracking_number': o.tracking_number,
                'customer_notes': o.customer_notes,
                'placed_at': o.placed_at,
                'updated_at': o.updated_at,
                'items': [
                    {
                        'product_name': it.product_name,
                        'variant_name': it.variant_name,
                        'sku': it.sku,
                        'quantity': it.quantity,
                        'unit_price': str(it.unit_price),
                        'total_price': str(it.total_price),
                    }
                    for it in o.items.all()
                ],
            }
        )
    value['orders.json'] = orders
    value['returns_and_withdrawals.json'] = {
        'returns': list(
            ReturnRequest.objects.filter(order__customer=customer).values(
                'order__order_number', 'rma_number', 'state', 'reason', 'customer_note'
            )
        ),
        'withdrawals': list(
            WithdrawalNotice.objects.filter(order__customer=customer).values(
                'order__order_number', 'name', 'email', 'statement', 'outcome', 'submitted_at'
            )
        ),
    }
    return value


def on_erasure_blockers(value, customer=None, **kwargs):
    """An order that is still to be sent needs its address."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415
    from plugins.installed.orders.reports import counted  # noqa: PLC0415
    from plugins.installed.orders.services import line_ships  # noqa: PLC0415

    mine = Order.objects.filter(customer=customer)
    # A free replacement is no sale, so the sales rule leaves it out; it still has to be sent.
    replacements = mine.filter(source='exchange', total=0).exclude(payment_status='released')
    waiting = Order.objects.filter(
        pk__in=[
            *counted(mine).values_list('pk', flat=True),
            *replacements.values_list('pk', flat=True),
        ],
        status__in=('pending', 'confirmed', 'processing', 'partially_fulfilled', 'fulfilled'),
    )
    for order in waiting.prefetch_related('items__product', 'items__variant'):
        if any(line_ships(item) for item in order.items.all()):
            value.append(f'order {order.order_number} has not been sent yet')
    return value


def _scrub_timeline(order, known: set[str]) -> None:
    """The timeline keeps what happened, without the names and addresses in its words."""
    for event in order.events.exclude(message=''):
        message = event.message
        for text in sorted(known, key=len, reverse=True):
            message = message.replace(text, '[redacted]')
        if message != event.message:
            event.message = message
            event.save(update_fields=['message'])


def _names(order, said) -> set[str]:
    """Every way this order's timeline may have written the person down."""
    found = {order.email, *said}
    for address in (order.shipping_address, order.billing_address):
        parts = address or {}
        found.add(f'{parts.get("first_name", "")} {parts.get("last_name", "")}'.strip())
    return {text for text in found if text and len(text) > 2}


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """Keep order rows for accounting; scrub every identifying field."""
    from plugins.installed.orders.models import Cart, Order, WithdrawalNotice  # noqa: PLC0415
    from plugins.installed.orders.refunds import ReturnRequest  # noqa: PLC0415

    Cart.objects.filter(customer=customer).delete()
    account = {customer.email, f'{customer.first_name} {customer.last_name}'.strip()}
    for o in Order.objects.filter(customer=customer).prefetch_related('events'):
        said = WithdrawalNotice.objects.filter(order=o).values_list('name', 'email')
        _scrub_timeline(o, _names(o, account.union(*said)))
    ReturnRequest.objects.filter(order__customer=customer).update(customer_note='', staff_note='')
    WithdrawalNotice.objects.filter(order__customer=customer).update(
        name='Deleted user', email=sentinel_email, statement='[redacted]'
    )
    for o in Order.objects.filter(customer=customer):
        o.email = sentinel_email
        o.customer_notes = '[redacted]'
        o.ip_address = None
        o.user_agent = ''
        o.shipping_address = {'redacted': True}
        o.billing_address = {'redacted': True}
        o.staff_notes = ''
        o.metadata = {k: v for k, v in (o.metadata or {}).items() if k not in _PERSONAL}
        o.save(
            update_fields=[
                'email',
                'customer_notes',
                'ip_address',
                'user_agent',
                'shipping_address',
                'billing_address',
                'staff_notes',
                'metadata',
            ]
        )
