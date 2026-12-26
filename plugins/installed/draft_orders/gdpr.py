"""draft_orders' slice of the GDPR export and erasure."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'DraftOrder'}


def _drafts(customer):
    from plugins.installed.draft_orders.models import DraftOrder  # noqa: PLC0415

    return theirs(DraftOrder.objects.all(), customer, email='customer_email')


def on_customer_export(value, customer=None, **kwargs):
    value['draft_orders.json'] = [
        {
            'number': d.number,
            'status': d.status,
            'email': d.customer_email,
            'shipping_address': d.shipping_address,
            'billing_address': d.billing_address,
            'created_at': d.created_at,
            'items': list(d.lines.values('product_name', 'sku', 'quantity')),
        }
        for d in _drafts(customer).prefetch_related('lines')
    ]
    return value


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    _drafts(customer).update(
        customer_email=sentinel_email, shipping_address={}, billing_address={}, note=''
    )
