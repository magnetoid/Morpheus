"""Linda's webhook tools: send failed deliveries again."""

from __future__ import annotations

from core.agents.tools import ToolError, ToolResult
from morpheus.core import tool


@tool(
    name='webhooks.replay',
    description=(
        'Send failed webhook deliveries again from their first attempt. With `delivery` '
        '(an id from the delivery log) only that one; otherwise every failed or dead '
        'one, narrowed by `endpoint` (its name) and `event`.'
    ),
    scopes=['system.write'],
    schema={
        'type': 'object',
        'properties': {
            'delivery': {'type': 'string', 'description': 'One delivery id.'},
            'endpoint': {'type': 'string', 'description': "The endpoint's name."},
            'event': {'type': 'string', 'description': 'An event name, e.g. order.paid.'},
        },
    },
)
def replay_tool(*, delivery: str = '', endpoint: str = '', event: str = '') -> ToolResult:
    import uuid

    from plugins.installed.webhooks_ui.models import WebhookDelivery
    from plugins.installed.webhooks_ui.services import replay

    rows = WebhookDelivery.objects.all()
    if delivery:
        try:
            rows = rows.filter(pk=uuid.UUID(delivery))
        except ValueError as e:
            raise ToolError('delivery is not a delivery id.') from e
    if endpoint:
        rows = rows.filter(endpoint__name__iexact=endpoint.strip())
    if event:
        rows = rows.filter(event_name=event.strip())
    sent = replay(rows)
    return ToolResult(output={'replayed': sent}, display=f'{sent} deliveries sent again.')
