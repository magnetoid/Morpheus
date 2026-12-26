"""drops' slice of the GDPR export and erasure: draw tickets and the waiting list."""

from __future__ import annotations

COVERS = {'DropTicket', 'Waitlist'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.drops.models import DropTicket, Waitlist  # noqa: PLC0415

    value['drops.json'] = {
        'tickets': list(
            DropTicket.objects.filter(customer=customer).values('drop__product__name', 'invited_at')
        ),
        'waiting_for': list(
            Waitlist.objects.filter(customer=customer).values('product__name', 'joined_at')
        ),
    }
    return value


def on_customer_anonymise(customer=None, **kwargs):
    from plugins.installed.drops.models import DropTicket, Waitlist  # noqa: PLC0415

    DropTicket.objects.filter(customer=customer).delete()
    Waitlist.objects.filter(customer=customer).delete()
