"""inventory's slice of the GDPR export and erasure: back-in-stock sign-ups."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'BackInStockSubscription'}


def _signups(customer):
    from plugins.installed.inventory.models import BackInStockSubscription  # noqa: PLC0415

    return theirs(BackInStockSubscription.objects.all(), customer, email='email')


def on_customer_export(value, customer=None, **kwargs):
    value['back_in_stock.json'] = list(
        _signups(customer).values('product__name', 'email', 'created_at')
    )
    return value


def on_customer_anonymise(customer=None, **kwargs):
    _signups(customer).delete()
