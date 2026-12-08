"""The record of data exports and deletions, for Linda.

Read only: a customer exercises these rights on their own account page, and deleting
a person's data cannot be undone, so an agent never does it.
"""

from __future__ import annotations

from morpheus.core import ToolResult, tool


@tool(
    name='privacy.requests',
    description=(
        'The data exports and account deletions customers asked for, newest first: what, when '
        'and whether it was done. Reads the record only.'
    ),
    scopes=['crm.read'],
    schema={
        'type': 'object',
        'properties': {
            'kind': {'type': 'string', 'enum': ['export', 'erasure']},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'default': 20},
        },
    },
)
def privacy_requests_tool(*, kind: str = '', limit: int = 20) -> ToolResult:
    from plugins.installed.gdpr.models import DataRequest

    qs = DataRequest.objects.filter(kind=kind) if kind else DataRequest.objects.all()
    rows = [
        {
            'kind': r.kind,
            'status': r.status,
            # Someone who had their data deleted is not named again.
            'email': r.email if r.kind != 'erasure' else '',
            'asked': r.created_at.isoformat(),
            'done': r.completed_at.isoformat() if r.completed_at else None,
        }
        for r in qs[: max(1, min(int(limit or 20), 100))]
    ]
    return ToolResult(
        output={'requests': rows, 'total': qs.count()}, display=f'{qs.count()} privacy requests'
    )
