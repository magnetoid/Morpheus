"""Agent commands for review moderation. The Review model is owned by catalog
(`requires = ['catalog']`); these tools let Linda triage the moderation queue —
list pending reviews, approve them, or delete spam. Contributed via
`ReviewsPlugin.contribute_agent_tools`, so they vanish when reviews is disabled.
"""

from __future__ import annotations

from core.agents.tools import ToolResult
from morpheus.core import tool


def _brief(r) -> dict:
    return {
        'id': str(r.id),
        'product': getattr(r.product, 'slug', '') or str(r.product_id),
        'rating': r.rating,
        'title': r.title,
        'body': (r.body or '')[:280],
        'is_approved': r.is_approved,
        'reply': r.merchant_reply,
        'verified_purchase': r.is_verified_purchase,
        'created_at': r.created_at.isoformat() if r.created_at else None,
    }


@tool(
    name='reviews.list_pending',
    description='List product reviews awaiting moderation (not yet approved), newest first.',
    scopes=['catalog.read'],
    schema={
        'type': 'object',
        'properties': {'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 20}},
    },
)
def reviews_list_pending_tool(*, limit: int = 20) -> ToolResult:
    from plugins.installed.catalog.models import Review

    try:
        n = max(1, min(int(limit or 20), 50))
    except (TypeError, ValueError):
        n = 20
    rows = [
        _brief(r)
        for r in Review.objects.select_related('product')
        .filter(is_approved=False)
        .order_by('-created_at')[:n]
    ]
    return ToolResult(
        output={'pending': rows, 'count': len(rows)}, display=f'{len(rows)} pending review(s).'
    )


def _get(review_id: str):
    from plugins.installed.catalog.models import Review

    return Review.objects.select_related('product').filter(id=review_id).first()


@tool(
    name='reviews.approve',
    description='Approve a pending review so it appears on the storefront.',
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {'review_id': {'type': 'string'}},
        'required': ['review_id'],
    },
)
def reviews_approve_tool(*, review_id: str) -> ToolResult:
    from plugins.installed.reviews.dashboard import decide

    r = _get(review_id)
    if r is None:
        return ToolResult(output={'error': f'no review {review_id!r}'})
    if not r.is_approved:
        decide(r, approved=True)
    return ToolResult(output=_brief(r), display='Review approved.')


@tool(
    name='reviews.hide',
    description='Hide a published review from the storefront. reviews.approve shows it again.',
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {'review_id': {'type': 'string'}},
        'required': ['review_id'],
    },
)
def reviews_hide_tool(*, review_id: str) -> ToolResult:
    from plugins.installed.reviews.dashboard import decide

    r = _get(review_id)
    if r is None:
        return ToolResult(output={'error': f'no review {review_id!r}'})
    decide(r, approved=False)
    return ToolResult(output=_brief(r), display='Review hidden.')


@tool(
    name='reviews.list',
    description='List product reviews, newest first: all, published, hidden, or 1-2 stars.',
    scopes=['catalog.read'],
    schema={
        'type': 'object',
        'properties': {
            'show': {'type': 'string', 'enum': ['all', 'published', 'hidden', 'low_star']},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 20},
        },
    },
)
def reviews_list_tool(*, show: str = 'all', limit: int = 20) -> ToolResult:
    from plugins.installed.catalog.models import Review

    where = {
        'published': {'is_approved': True},
        'hidden': {'is_approved': False},
        'low_star': {'rating__lte': 2},
    }.get(show, {})
    qs = Review.objects.select_related('product').filter(**where).order_by('-created_at')
    rows = [_brief(r) for r in qs[: max(1, min(int(limit or 20), 50))]]
    return ToolResult(output={'reviews': rows}, display=f'{len(rows)} review(s).')


@tool(
    name='reviews.reply',
    description=(
        "Write the shop's public reply to a review. It shows under the review on the "
        'product page, signed with the store name, and replaces an earlier reply; an '
        'empty `reply` removes it. Never put personal data or order details in it.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'review_id': {'type': 'string'},
            'reply': {'type': 'string', 'maxLength': 2000},
        },
        'required': ['review_id', 'reply'],
    },
    requires_approval=True,
)
def reviews_reply_tool(*, review_id: str, reply: str) -> ToolResult:
    from plugins.installed.reviews.replies import set_reply

    r = _get(review_id)
    if r is None:
        return ToolResult(output={'error': f'no review {review_id!r}'})
    shown = set_reply(r, reply)
    return ToolResult(output=_brief(r), display='Reply posted.' if shown else 'Reply removed.')


@tool(
    name='reviews.delete',
    description=(
        'Delete a review (spam / abuse). Permanent — confirm with the user first. '
        'To merely keep a review hidden, leave it unapproved instead.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {'review_id': {'type': 'string'}},
        'required': ['review_id'],
    },
    requires_approval=True,
)
def reviews_delete_tool(*, review_id: str) -> ToolResult:
    r = _get(review_id)
    if r is None:
        return ToolResult(output={'error': f'no review {review_id!r}'})
    brief = _brief(r)
    r.delete()
    return ToolResult(output={'deleted': True, 'review': brief}, display='Review deleted.')
