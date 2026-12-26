"""b2b's slice of the GDPR export and erasure: the quotes a person was sent."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'Quote'}


def _quotes(customer):
    from plugins.installed.b2b.models import Quote  # noqa: PLC0415

    return theirs(
        Quote.objects.all(), customer, account='contact', email='contact_email', link_proves=False
    )


def on_customer_export(value, customer=None, **kwargs):
    value['quotes.json'] = [
        {
            'number': q.quote_number,
            'state': q.state,
            'email': q.contact_email,
            'note': q.note_to_customer,
            'created_at': q.created_at,
            'items': list(q.lines.values('description', 'quantity')),
        }
        for q in _quotes(customer).prefetch_related('lines')
    ]
    return value


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """The company's quote stays; the person leaves it, and their link stops working."""
    _quotes(customer).update(
        contact=None,
        contact_email=sentinel_email,
        note_to_customer='',
        internal_note='',
        token=None,
    )
