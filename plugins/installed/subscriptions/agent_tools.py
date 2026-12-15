"""Agent commands for subscriptions — lets Linda list a customer's
subscriptions and pause / resume / cancel them. Contributed via
`SubscriptionsPlugin.contribute_agent_tools` (present only while enabled).
"""

from __future__ import annotations

from core.agents.tools import ToolResult
from morpheus.core import tool


def _plan_name(sub) -> str:
    plan = getattr(sub, 'plan', None)
    return getattr(plan, 'name', '') or str(plan or '')


def _brief(sub) -> dict:
    return {
        'id': str(sub.id),
        'customer': getattr(sub.customer, 'email', '') or str(sub.customer_id),
        'plan': _plan_name(sub),
        'state': sub.state,
        'cancel_at_period_end': sub.cancel_at_period_end,
        'current_period_end': sub.current_period_end.isoformat()
        if sub.current_period_end
        else None,
    }


@tool(
    name='subscriptions.list',
    description=(
        'List subscriptions, newest first. Filter by customer email and/or state '
        '(trialing/active/past_due/paused/cancelled/expired).'
    ),
    scopes=['orders.read'],
    schema={
        'type': 'object',
        'properties': {
            'email': {'type': 'string', 'description': 'Filter by customer email.'},
            'state': {'type': 'string', 'description': 'Filter by subscription state.'},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 20},
        },
    },
)
def subscriptions_list_tool(*, email: str = '', state: str = '', limit: int = 20) -> ToolResult:
    from plugins.installed.subscriptions.models import Subscription

    qs = Subscription.objects.select_related('customer', 'plan').all()
    if email.strip():
        qs = qs.filter(customer__email__iexact=email.strip())
    if state.strip():
        qs = qs.filter(state=state.strip())
    try:
        n = max(1, min(int(limit or 20), 50))
    except (TypeError, ValueError):
        n = 20
    rows = [_brief(s) for s in qs[:n]]
    return ToolResult(
        output={'subscriptions': rows, 'count': len(rows)}, display=f'{len(rows)} subscription(s).'
    )


def _get(subscription_id: str):
    from plugins.installed.subscriptions.models import Subscription

    return (
        Subscription.objects.select_related('customer', 'plan').filter(id=subscription_id).first()
    )


def _apply(subscription_id: str, change, done: str, **kwargs) -> ToolResult:
    """Run one ``self_service`` change, which reaches the billing provider first."""
    from plugins.installed.subscriptions import self_service

    sub = _get(subscription_id)
    if sub is None:
        return ToolResult(output={'error': f'no subscription {subscription_id!r}'})
    result = getattr(self_service, change)(sub, by='agent', **kwargs)
    if not result.ok:
        return ToolResult(output={'error': result.reason}, display=result.reason)
    return ToolResult(output=_brief(sub), display=done)


@tool(
    name='subscriptions.pause',
    description='Pause an active or trialing subscription. Reversible with subscriptions.resume.',
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {'subscription_id': {'type': 'string'}},
        'required': ['subscription_id'],
    },
)
def subscriptions_pause_tool(*, subscription_id: str) -> ToolResult:
    return _apply(subscription_id, 'pause', 'Paused; billing stops until it is resumed.')


@tool(
    name='subscriptions.resume',
    description='Resume a paused subscription back to active.',
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {'subscription_id': {'type': 'string'}},
        'required': ['subscription_id'],
    },
)
def subscriptions_resume_tool(*, subscription_id: str) -> ToolResult:
    return _apply(subscription_id, 'resume', 'Resumed; billing starts again.')


@tool(
    name='subscriptions.cancel',
    description=(
        'Cancel a subscription. By default cancels at the end of the current '
        'period (the customer keeps access until then); pass at_period_end=false '
        'to cancel immediately. Confirm with the user first — this affects billing.'
    ),
    scopes=['orders.cancel'],
    schema={
        'type': 'object',
        'properties': {
            'subscription_id': {'type': 'string'},
            'at_period_end': {'type': 'boolean', 'default': True},
        },
        'required': ['subscription_id'],
    },
    requires_approval=True,
)
def subscriptions_cancel_tool(*, subscription_id: str, at_period_end: bool = True) -> ToolResult:
    done = 'Ends at the end of its period.' if at_period_end else 'Cancelled now.'
    return _apply(subscription_id, 'cancel', done, at_period_end=at_period_end)
