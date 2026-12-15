"""Cancel, pause and resume a subscription: the one path for every door.

The membership page, the staff dashboard and Linda's tools all come here, so a
change reaches the billing provider before the store records it. Before v0.217.0
Linda's tools changed only the local row: a "cancelled" member went on being
billed by Stripe.

Each function locks the row, checks the state, asks the provider through
``StripeSubscriptionAdapter`` (which also mirrors the change locally, and leaves
the row as it was when Stripe refuses), records a ``SubscriptionEvent`` and fires
the matching event after commit. A subscription with no provider id changes
locally only.
"""

from __future__ import annotations

from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from morpheus.core import events, hook_registry


@dataclass
class Result:
    ok: bool
    reason: str = ''


_OPEN = ('active', 'trialing', 'past_due', 'paused')


def _locked(subscription):
    from plugins.installed.subscriptions.models import Subscription

    return Subscription.objects.select_for_update().select_related('plan').get(pk=subscription.pk)


def _finish(sub, kind: str, event: str, by: str, **extra) -> None:
    from plugins.installed.subscriptions.models import SubscriptionEvent

    SubscriptionEvent.objects.create(subscription=sub, kind=kind, meta={'by': by, **extra})
    transaction.on_commit(lambda: hook_registry.fire(event, subscription=sub, by=by, **extra))


def _adapter():
    from plugins.installed.subscriptions.billing import StripeSubscriptionAdapter

    return StripeSubscriptionAdapter


def cancel(subscription, *, by: str, at_period_end: bool = True) -> Result:
    """End a subscription, at the end of its period (access kept until then) or now."""
    with transaction.atomic():
        sub = _locked(subscription)
        if sub.state not in _OPEN:
            return Result(False, f'This subscription is already {sub.get_state_display().lower()}.')
        if at_period_end and sub.cancel_at_period_end:
            return Result(False, 'This subscription already ends at the end of its period.')
        # Nothing ends a providerless row at its period end but our own task, and a row
        # with no paid-until date (a free plan) has no end to wait for.
        if (
            at_period_end
            and not sub.provider_subscription_id
            and (sub.current_period_end is None or sub.current_period_end <= timezone.now())
        ):
            at_period_end = False
        outcome = _adapter().cancel_subscription(sub, at_period_end=at_period_end)
        if not outcome.get('success'):
            return Result(False, outcome.get('error') or 'The billing provider refused the change.')
        _finish(sub, 'cancelled', events.SUBSCRIPTION_CANCELLED, by, at_period_end=at_period_end)
    subscription.refresh_from_db()
    return Result(True)


def pause(subscription, *, by: str) -> Result:
    """Stop billing and perks until resumed."""
    with transaction.atomic():
        sub = _locked(subscription)
        if sub.state not in ('active', 'trialing'):
            return Result(
                False, f'A {sub.get_state_display().lower()} subscription cannot be paused.'
            )
        outcome = _adapter().pause_subscription(sub)
        if not outcome.get('success'):
            return Result(False, outcome.get('error') or 'The billing provider refused the change.')
        _finish(sub, 'paused', events.SUBSCRIPTION_PAUSED, by)
    subscription.refresh_from_db()
    return Result(True)


def resume(subscription, *, by: str) -> Result:
    """Start billing and perks again after a pause."""
    with transaction.atomic():
        sub = _locked(subscription)
        if sub.state != 'paused':
            return Result(False, 'Only a paused subscription can be resumed.')
        outcome = _adapter().resume_subscription(sub)
        if not outcome.get('success'):
            return Result(False, outcome.get('error') or 'The billing provider refused the change.')
        _finish(sub, 'resumed', events.SUBSCRIPTION_RESUMED, by)
    subscription.refresh_from_db()
    return Result(True)
