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
    if not draft.lines.exists():
        raise ToolError('Add at least one line first.')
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


def _find(number: str):
    from plugins.installed.draft_orders.models import DraftOrder

    draft = DraftOrder.objects.filter(number__iexact=(number or '').strip()).first()
    if draft is None:
        raise ToolError(f'No draft with number {number}')
    return draft


def _draft_row(draft) -> dict:
    draft.refresh_from_db()
    return {
        'number': draft.number,
        'status': draft.status,
        'customer_email': draft.customer_email,
        'country': (draft.shipping_address or {}).get('country', ''),
        'note': draft.note,
        'lines': [
            {
                'id': str(line.pk),
                'product': line.product_name,
                'sku': line.sku,
                'unit_price': str(line.unit_price.amount),
                'quantity': line.quantity,
            }
            for line in draft.lines.all()
        ],
        'total': str(draft.total.amount),
        'currency': str(draft.total.currency),
    }


@tool(
    name='draft_orders.get',
    description='One draft order: its customer, lines (with their ids) and total.',
    scopes=['orders.read'],
    schema={'type': 'object', 'properties': {'number': {'type': 'string'}}, 'required': ['number']},
)
def get_draft_tool(*, number: str) -> ToolResult:
    return ToolResult(output=_draft_row(_find(number)))


@tool(
    name='draft_orders.create',
    description=(
        'Start a draft order (a quote or a phone order) for a customer, by email. Add goods '
        'with draft_orders.add_line. Nothing is charged, reserved or sent.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'customer_email': {'type': 'string'},
            'note': {'type': 'string', 'description': 'The customer sees it on the order.'},
        },
        'required': ['customer_email'],
    },
    requires_approval=True,
)
def create_draft_tool(*, customer_email: str, note: str = '') -> ToolResult:
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    from plugins.installed.draft_orders import services

    email = (customer_email or '').strip()
    try:
        validate_email(email)
    except ValidationError:
        raise ToolError(f'{customer_email!r} is not an email address') from None
    # No account is attached: an address an account gives is not proof it is theirs.
    # The order joins their account once they confirm it.
    draft = services.create_draft(email=email, note=note)
    return ToolResult(output=_draft_row(draft), display=f'Started draft {draft.number}')


@tool(
    name='draft_orders.add_line',
    description=(
        "Add goods to an open draft order: by the SKU of something in the catalogue, at today's "
        'price unless you give one, or a product_name and unit_price of your own.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'number': {'type': 'string'},
            'sku': {'type': 'string'},
            'product_name': {'type': 'string'},
            'unit_price': {'type': 'number', 'minimum': 0},
            'quantity': {'type': 'integer', 'minimum': 1, 'default': 1},
        },
        'required': ['number'],
    },
    requires_approval=True,
)
def add_draft_line_tool(
    *,
    number: str,
    sku: str = '',
    product_name: str = '',
    unit_price: float | None = None,
    quantity: int = 1,
) -> ToolResult:
    from plugins.installed.catalog.models import Product, ProductVariant
    from plugins.installed.catalog.variants import ensure_stock_variant
    from plugins.installed.draft_orders import services

    draft, variant, sku = _find(number), None, (sku or '').strip()
    if sku:
        found = list(
            ProductVariant.objects.select_related('product').filter(
                sku__iexact=sku, is_active=True, product__status='active'
            )[:2]
        )
        if len(found) > 1:
            raise ToolError(f'More than one product has the SKU {sku}')
        variant = found[0] if found else None
        if variant is None:
            # A product sold in one form is named by its own SKU.
            product = Product.objects.filter(sku__iexact=sku, status='active').first()
            if product is not None:
                if product.variants.filter(is_active=True).count() > 1:
                    raise ToolError(f'{product.name} comes in several forms: name one by its SKU')
                variant = product.variants.filter(is_active=True).first() or (
                    ensure_stock_variant(product)
                )
        if variant is None and not product_name:
            raise ToolError(f'Nothing on sale that ships has the SKU {sku}')
    if variant is None and unit_price is None:
        raise ToolError('Give a SKU, or a product_name with its unit_price')
    try:
        services.add_line(
            draft,
            variant=variant,
            name=(product_name or '').strip(),
            sku=sku,
            unit_price=unit_price,
            quantity=quantity,
        )
    except ValueError as e:
        raise ToolError(str(e)) from None
    row = _draft_row(draft)
    return ToolResult(output=row, display=f'Draft {draft.number}: {row["total"]} {row["currency"]}')


@tool(
    name='draft_orders.remove_line',
    description='Take a line off an open draft order, by the line id draft_orders.get gives.',
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {'number': {'type': 'string'}, 'line_id': {'type': 'string'}},
        'required': ['number', 'line_id'],
    },
    requires_approval=True,
)
def remove_draft_line_tool(*, number: str, line_id: str) -> ToolResult:
    from plugins.installed.draft_orders import services

    draft = _find(number)
    line = next((x for x in draft.lines.all() if str(x.pk) == line_id), None)
    if line is None:
        raise ToolError(f'Draft {draft.number} has no line {line_id}')
    try:
        services.remove_line(draft, line)
    except ValueError as e:
        raise ToolError(str(e)) from None
    return ToolResult(output=_draft_row(draft), display=f'Took {line.product_name} off')


@tool(
    name='draft_orders.cancel',
    description='Cancel an open draft order. It cannot be reopened.',
    scopes=['orders.write'],
    schema={'type': 'object', 'properties': {'number': {'type': 'string'}}, 'required': ['number']},
    requires_approval=True,
)
def cancel_draft_tool(*, number: str) -> ToolResult:
    from plugins.installed.draft_orders import services

    draft = _find(number)
    try:
        services.cancel_draft(draft)
    except ValueError as e:
        raise ToolError(str(e)) from None
    return ToolResult(output=_draft_row(draft), display=f'Cancelled draft {draft.number}')
