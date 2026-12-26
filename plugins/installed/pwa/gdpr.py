"""pwa's slice of the GDPR export and erasure: browser notification sign-ups."""

from __future__ import annotations

COVERS = {'PushSubscription'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.pwa.models import PushSubscription  # noqa: PLC0415

    value['push_notifications.json'] = list(
        PushSubscription.objects.filter(customer=customer).values(
            'user_agent', 'topics', 'is_active', 'created_at'
        )
    )
    return value


def on_customer_anonymise(customer=None, **kwargs):
    from plugins.installed.pwa.models import PushSubscription  # noqa: PLC0415

    PushSubscription.objects.filter(customer=customer).delete()
