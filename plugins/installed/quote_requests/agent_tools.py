"""Linda's quote request tools (v0.228.0)."""

# ruff: noqa: PLC0415
from __future__ import annotations

from morpheus.core import ToolError, ToolResult, tool


@tool(
    name='quote_requests.list',
    description="List visitors' requests for a quote, newest first: who asked, for which "
    'product, what for, where, how many, and the draft quote to price and send.',
    scopes=['b2b.read'],
    schema={
        'type': 'object',
        'properties': {
            'state': {'type': 'string', 'enum': ['new', 'quoted', 'closed']},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 25},
        },
    },
)
def list_tool(*, state: str = '', limit: int = 25) -> ToolResult:
    from plugins.installed.quote_requests.models import QuoteRequest

    qs = QuoteRequest.objects.select_related('product', 'quote')
    if state:
        qs = qs.filter(state=state)
    rows = list(qs[: max(1, min(int(limit or 25), 50))])
    return ToolResult(
        output={
            'requests': [
                {
                    'id': str(r.pk),
                    'name': r.name,
                    'email': r.email,
                    'phone': r.phone,
                    'product': r.product.name if r.product else '',
                    'use': r.get_use_display(),
                    'country': r.country,
                    'quantity': r.quantity,
                    'message': r.message,
                    'state': r.state,
                    'quote_number': r.quote.quote_number if r.quote else '',
                    'created_at': r.created_at.isoformat(),
                }
                for r in rows
            ]
        }
    )


@tool(
    name='quote_requests.close',
    description='Mark a quote request closed (answered, or not going ahead).',
    scopes=['b2b.write'],
    schema={
        'type': 'object',
        'properties': {'id': {'type': 'string'}},
        'required': ['id'],
    },
)
def close_tool(*, id: str) -> ToolResult:  # noqa: A002 — the tool's argument name
    from django.core.exceptions import ValidationError

    from plugins.installed.quote_requests.models import QuoteRequest

    try:
        row = QuoteRequest.objects.filter(pk=id).first()
    except (ValidationError, ValueError):
        row = None
    if row is None:
        raise ToolError('No quote request has that id.')
    row.state = 'closed'
    row.save(update_fields=['state'])
    return ToolResult(output={'id': str(row.pk), 'state': row.state})


@tool(
    name='quote_requests.mark',
    description='Mark a product as sold by quote (no price or cart button; a quote form '
    'instead), or unmark it.',
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'slug': {'type': 'string'},
            'sold_by_quote': {'type': 'boolean'},
        },
        'required': ['slug', 'sold_by_quote'],
    },
)
def mark_tool(*, slug: str, sold_by_quote: bool) -> ToolResult:
    from plugins.installed.catalog.models import Product
    from plugins.installed.quote_requests.selling import mark

    product = Product.objects.filter(slug=slug).first()
    if product is None:
        raise ToolError('No product has that slug.')
    if product.product_type == 'service':
        raise ToolError('A bookable service is never sold by quote.')
    return ToolResult(output={'slug': slug, 'sold_by_quote': mark(product, bool(sold_by_quote))})
