"""ai_stylist's slice of the GDPR export and erasure: the shopper's chats."""

from __future__ import annotations

COVERS = {'StylistSession', 'StylistTurn'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.ai_stylist.models import StylistSession  # noqa: PLC0415

    value['stylist_chats.json'] = [
        list(s.turns.values('role', 'content', 'at'))
        for s in StylistSession.objects.filter(customer=customer).prefetch_related('turns')
    ]
    return value


def on_customer_anonymise(customer=None, **kwargs):
    from plugins.installed.ai_stylist.models import StylistSession  # noqa: PLC0415

    StylistSession.objects.filter(customer=customer).delete()
