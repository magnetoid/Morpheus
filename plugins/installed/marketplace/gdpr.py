"""marketplace's slice of the GDPR export and erasure: an application to sell."""

from __future__ import annotations

COVERS = {'VendorApplication'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.marketplace.models import VendorApplication  # noqa: PLC0415

    value['vendor_application.json'] = list(
        VendorApplication.objects.filter(user=customer).values(
            'business_name',
            'contact_email',
            'description',
            'tax_id',
            'payout_method',
            'status',
            'submitted_at',
        )
    )
    return value


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """An application that led nowhere goes; an approved one is a business record and
    keeps the company and its tax number."""
    from plugins.installed.marketplace.models import VendorApplication  # noqa: PLC0415

    mine = VendorApplication.objects.filter(user=customer)
    mine.exclude(status='approved').delete()
    mine.update(contact_email=sentinel_email, description='', documents=[], notes='')
