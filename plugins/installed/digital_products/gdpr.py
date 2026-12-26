"""digital_products' slice of the GDPR export and erasure: downloads of what was bought."""

from __future__ import annotations

COVERS = {'DownloadToken'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.digital_products.models import DownloadToken  # noqa: PLC0415

    value['downloads.json'] = list(
        DownloadToken.objects.filter(order__customer=customer).values(
            'order__order_number', 'product__name', 'last_downloaded_ip', 'created_at'
        )
    )
    return value


def on_customer_anonymise(customer=None, **kwargs):
    from plugins.installed.digital_products.models import DownloadToken  # noqa: PLC0415

    DownloadToken.objects.filter(order__customer=customer).update(last_downloaded_ip=None)
