"""Agent tools for draft orders."""

from __future__ import annotations

from core.sale_countries import CountryNeeded, NotSoldInCountry
from morpheus.core import ToolError, ToolResult, tool


@tool(
    name='draft_orders.list',
    description='List recent draft orders.',
    scopes=['orders.read'],
    schema={'type': 'object', 'properties': {'limit': {'type': 'integer', 'default': 50}}},
)
def list_drafts_tool(*, limit: int = 50) -> ToolResult:
    from plugins.installed.draft_orders.models import DraftOrder

    qs = DraftOrder.objects.order_by('-created_at')[: max(1, min(limit, 200))]
    rows = [
        {
            'number': d.number,
            'status': d.status,
            'customer_email': d.customer_email,
            'total': str(d.total.amount),
            'currency': str(d.total.currency),
            'created_at': d.created_at.isoformat(),
        }
        for d in qs
    ]
    return ToolResult(output={'drafts': rows}, display=f'{len(rows)} draft order(s)')


@tool(
    name='draft_orders.convert',
    description='Convert a draft order to a real order.',
    scopes=['orders.write'],
    schema={'type': 'object', 'properties': {'number': {'type': 'string'}}, 'required': ['number']},
    requires_approval=True,
)
def convert_draft_tool(*, number: str) -> ToolResult:
    from plugins.installed.draft_orders import services
    from plugins.installed.draft_orders.models import DraftOrder

    try:
        draft = DraftOrder.objects.get(number=number)
    except DraftOrder.DoesNotExist as e:
        raise ToolError(f'No draft with number {number}') from e
    services.recalc(draft)
    try:
        order = services.convert_to_order(draft)
    except (NotSoldInCountry, CountryNeeded) as e:
        raise ToolError(f'{e} (draft_orders.set_country sets the country.)') from e
    return ToolResult(
        output={'order_number': order.order_number, 'order_id': str(order.id)},
        display=f'Converted draft {number} → order {order.order_number}',
    )


@tool(
    name='draft_orders.send_payment_link',
    description=(
        'Email the customer a link to pay a draft order. An open draft is converted to an '
        "order first, at the draft's prices; a converted one re-sends the link for its order."
    ),
    scopes=['orders.write'],
    schema={'type': 'object', 'properties': {'number': {'type': 'string'}}, 'required': ['number']},
    requires_approval=True,
)
def send_payment_link_tool(*, number: str) -> ToolResult:
    from plugins.installed.draft_orders import services
    from plugins.installed.draft_orders.models import DraftOrder
    from plugins.installed.payments import pay_link

    try:
        draft = DraftOrder.objects.get(number=number)
    except DraftOrder.DoesNotExist as e:
        raise ToolError(f'No draft with number {number}') from e
    try:
        order = services.send_payment_link(draft)
    except (services.PaymentLinkError, NotSoldInCountry, CountryNeeded) as e:
        raise ToolError(str(e)) from e
    return ToolResult(
        output={
            'order_number': order.order_number,
            'email': order.email,
            'pay_url': pay_link.pay_url(order),
        },
        display=f'Payment link for order {order.order_number} sent to {order.email}',
    )


@tool(
    name='draft_orders.set_country',
    description=(
        "Set the customer's country (a two-letter code) on an open draft order. A book sold "
        'only in some countries needs it before the draft can become an order.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {'number': {'type': 'string'}, 'country': {'type': 'string'}},
        'required': ['number', 'country'],
    },
    requires_approval=True,
)
def set_draft_country_tool(*, number: str, country: str) -> ToolResult:
    from plugins.installed.draft_orders import services
    from plugins.installed.draft_orders.models import DraftOrder

    draft = DraftOrder.objects.filter(number=number).first()
    if draft is None:
        raise ToolError(f'No draft with number {number}')
    try:
        code = services.set_country(draft, country)
    except ValueError as e:
        raise ToolError(str(e)) from e
    return ToolResult(
        output={'number': number, 'country': code}, display=f'Draft {number}: country {code}'
    )
