"""quote_requests' slice of the GDPR export and erasure."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'QuoteRequest'}


def _requests(customer):
    from plugins.installed.quote_requests.models import QuoteRequest  # noqa: PLC0415

    return theirs(QuoteRequest.objects.all(), customer, account='', email='email')


def on_customer_export(value, customer=None, **kwargs):
    value['quote_requests.json'] = list(
        _requests(customer).values(
            'name',
            'email',
            'phone',
            'use',
            'country',
            'message',
            'product__name',
            'state',
            'created_at',
        )
    )
    return value


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """The request stays as a count of demand; who asked goes."""
    _requests(customer).update(
        name='Deleted user', email=sentinel_email, phone='', message='', page_url=''
    )
