"""What switching roles on would deny, read from what "log only" recorded."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

DAYS = 7


def staff_without_role():
    """Active staff, owners aside, who hold no role at all."""
    return (
        get_user_model()
        .objects.filter(is_staff=True, is_active=True, is_superuser=False, role_bindings=None)
        .order_by('email')
    )


def would_deny(days: int = DAYS) -> list[dict]:
    """Who would have been refused what in the last `days`, as their roles are now.

    ``[{'user', 'capabilities': [{'capability', 'days', 'last', 'target'}]}]``, the
    person with the most to lose first. `core.authz` records a permission once a day
    for each person, so `days` counts days, not clicks.
    """
    from core.audit.models import AuditEvent
    from plugins.installed.rbac.services import has_capability

    events = (
        AuditEvent.objects.filter(
            event_type='authz.would_deny',
            created_at__gte=timezone.now() - timedelta(days=days),
            actor__is_active=True,
            actor__is_staff=True,
        )
        .select_related('actor')
        .order_by('-created_at')
    )
    people: dict = {}
    for event in events.iterator(chunk_size=500):
        capability = (event.metadata or {}).get('capability')
        if not capability:
            continue
        rows = people.setdefault(event.actor, {})
        row = rows.setdefault(
            capability,
            {
                'capability': capability,
                'dates': set(),
                'last': event.created_at,
                'target': event.target,
            },
        )
        row['dates'].add(timezone.localdate(event.created_at))
    out = []
    for user, rows in people.items():
        lost = [
            {**{k: v for k, v in row.items() if k != 'dates'}, 'days': len(row['dates'])}
            for capability, row in sorted(rows.items())
            if not has_capability(user, capability)
        ]
        if lost:
            out.append({'user': user, 'capabilities': lost})
    return sorted(out, key=lambda p: -len(p['capabilities']))
