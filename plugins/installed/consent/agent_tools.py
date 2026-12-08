"""How shoppers answer the cookie banner, for Linda. Counts only, never a person."""

from __future__ import annotations

from datetime import timedelta

from morpheus.core import ToolResult, tool


@tool(
    name='privacy.cookie_choices',
    description=(
        'How shoppers answered the cookie banner: how many choices were made, and the share '
        'that accepted analytics, marketing and functional cookies.'
    ),
    scopes=['analytics.read'],
    schema={
        'type': 'object',
        'properties': {'days': {'type': 'integer', 'minimum': 1, 'maximum': 730, 'default': 30}},
    },
)
def cookie_choices_tool(*, days: int = 30) -> ToolResult:
    from django.db.models import Count, Q
    from django.utils import timezone

    from plugins.installed.consent.models import ConsentLog

    days = max(1, min(int(days or 30), 730))
    kinds = ('analytics', 'marketing', 'functional')
    found = ConsentLog.objects.filter(
        created_at__gte=timezone.now() - timedelta(days=days)
    ).aggregate(total=Count('pk'), **{k: Count('pk', filter=Q(**{k: True})) for k in kinds})
    total = found['total']
    return ToolResult(
        output={
            'days': days,
            'choices': total,
            'accepted_percent': {
                k: round(found[k] / total * 100, 1) if total else None for k in kinds
            },
        },
        display=f'{total} cookie choices in {days} days',
    )
