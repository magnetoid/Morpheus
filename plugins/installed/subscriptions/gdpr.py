"""subscriptions' slice of the GDPR export and erasure."""

from __future__ import annotations

COVERS = {'Subscription'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.subscriptions.models import Subscription  # noqa: PLC0415

    value['subscriptions.json'] = list(
        Subscription.objects.filter(customer=customer).values(
            'plan__name', 'state', 'started_at', 'current_period_end'
        )
    )
    return value


def on_customer_anonymise(customer=None, **kwargs):
    """Stop the billing now. Without this the account went and its card was still charged
    each period; when the provider refuses, nothing is erased and the person is told.
    Runs after every other app: a rollback cannot undo what the provider was told."""
    from plugins.installed.subscriptions import self_service  # noqa: PLC0415
    from plugins.installed.subscriptions.models import Subscription  # noqa: PLC0415

    for sub in Subscription.objects.filter(customer=customer, state__in=self_service._OPEN):
        result = self_service.cancel(sub, by='customer', at_period_end=False)
        if not result.ok:
            raise RuntimeError(f'subscription {sub.pk} could not be cancelled: {result.reason}')
