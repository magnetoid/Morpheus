"""UCP cart transfer (R15): `create_cart` / `get_cart` and the link that hands a cart over.

The Universal Commerce Protocol's cart capability (`dev.ucp.shopping.cart`) lets an
agent build a cart and send its person to the store with the cart's `continue_url`.
The tools take the spec's names and shapes (2026-08-25, MCP binding) and run on the
same agent cart as `cart.create` / `cart.add_item` (an `acp_session` cart, the ACP
resolver's IDOR and age guard, `CartService.add_item`'s stock and price rules).

The link moves the cart into the visitor's own cart (a signed-in shopper's lines are
kept and summed) and strips the agent's mark, so it works once and the agent can no
longer read or change what is now the person's cart. The store answers
`update_cart` and `cancel_cart` with nothing yet: an agent changes a cart by making
a new one.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from django.contrib import messages as flash
from django.core import signing
from django.core.exceptions import ValidationError
from django.http import HttpRequest, HttpResponseRedirect
from django.urls import reverse
from django.views.decorators.http import require_GET

from morpheus.core import ToolResult, tool
from plugins.installed.agent_mcp.well_known import UCP_VERSION

CAPABILITY = 'dev.ucp.shopping.cart'
SALT = 'morpheus.ucp-continue'
#: UCP's well-known total types; ACP's `items_base_amount` is not one.
_TOTAL_TYPES = {'subtotal', 'items_discount', 'discount', 'fulfillment', 'tax', 'fee', 'total'}

_META = {
    'type': 'object',
    'description': 'UCP request metadata (`ucp-agent.profile`, `idempotency-key`).',
}


def _envelope(status: str = 'success') -> dict[str, Any]:
    return {
        'version': UCP_VERSION,
        'status': status,
        'capabilities': {CAPABILITY: [{'version': UCP_VERSION}]},
    }


def _not_found() -> dict[str, Any]:
    return {
        'ucp': _envelope('error'),
        'messages': [
            {
                'type': 'error',
                'code': 'not_found',
                'content': 'No cart with that id, or it expired.',
            }
        ],
    }


def _ttl_minutes() -> int:
    from plugins.installed.agentic_checkout.views import _session_ttl_minutes  # noqa: PLC0415

    return _session_ttl_minutes()


def continue_url(cart) -> str:
    from core.utils.site import absolutize  # noqa: PLC0415

    token = signing.TimestampSigner(salt=SALT).sign(str(cart.pk))
    return absolutize(reverse('agentic_checkout:continue', args=[token]))


def _message(m: dict) -> dict[str, Any]:
    out = {'type': m.get('type') or 'error', 'content': m.get('content') or ''}
    if m.get('code'):
        out['code'] = m['code']
    return out


def _cart_out(cart, extra_messages: list[dict] | None = None) -> dict[str, Any]:
    from plugins.installed.agentic_checkout.views import _serialize  # noqa: PLC0415

    session = _serialize(cart, None, extra_messages=extra_messages)
    lines = [
        {
            'id': li['id'],
            'item': {
                'id': li['item']['id'],
                'title': li['item']['name'],
                'price': li['item']['unit_amount'],
            },
            'quantity': li['quantity'],
            'totals': li['totals'],
        }
        for li in session['line_items']
    ]
    expires = cart.updated_at + timedelta(minutes=_ttl_minutes())
    return {
        'ucp': _envelope(),
        'id': session['id'],
        'currency': session['currency'],
        'line_items': lines,
        'totals': [t for t in session['totals'] if t['type'] in _TOTAL_TYPES],
        'messages': [_message(m) for m in session['messages']],
        'continue_url': continue_url(cart),
        'expires_at': expires.isoformat().replace('+00:00', 'Z'),
    }


def _acp_line(raw: Any) -> dict[str, Any]:
    """A UCP line item as the ACP resolver takes it: `item.id` is a SKU, or the
    product or variant id the shop tools give."""
    raw = raw if isinstance(raw, dict) else {}
    item = raw.get('item') if isinstance(raw.get('item'), dict) else {}
    ref = str(item.get('id') or '')[:200]
    line: dict[str, Any] = {'id': ref, 'quantity': raw.get('quantity', 1)}
    try:
        uuid.UUID(ref)
    except ValueError:
        return line
    return {**line, 'product_id': ref, 'variant_id': ref}


@tool(
    name='create_cart',
    description=(
        'UCP cart (dev.ucp.shopping.cart): make a cart from `cart.line_items` '
        '([{"item": {"id": <SKU or product_id>}, "quantity": n}]). The answer has '
        'line items, totals in minor units and `continue_url`: send the person there '
        'to check out at the store.'
    ),
    scopes=['cart.write'],
    schema={
        'type': 'object',
        'properties': {
            'meta': _META,
            'cart': {
                'type': 'object',
                'properties': {'line_items': {'type': 'array', 'maxItems': 50}},
                'required': ['line_items'],
            },
        },
        'required': ['cart'],
    },
)
def create_cart_tool(*, cart: dict, meta: dict | None = None) -> ToolResult:
    from plugins.installed.agentic_checkout.views import (  # noqa: PLC0415
        _apply_line_items,
        _resolve_line_items,
    )
    from plugins.installed.orders.models import Cart  # noqa: PLC0415

    lines = [_acp_line(raw) for raw in (cart or {}).get('line_items') or []][:50]
    resolved, problems = _resolve_line_items(lines)
    made = Cart.objects.create(metadata={'acp_session': True, 'source': 'ucp'})
    problems += _apply_line_items(made, resolved, currency=None)
    return ToolResult(output=_cart_out(made, problems))


@tool(
    name='get_cart',
    description='UCP cart (dev.ucp.shopping.cart): read a cart made with create_cart, by `id`.',
    scopes=['cart.read'],
    schema={
        'type': 'object',
        'properties': {'meta': _META, 'id': {'type': 'string', 'maxLength': 100}},
        'required': ['id'],
    },
)
def get_cart_tool(*, id: str, meta: dict | None = None) -> ToolResult:  # noqa: A002 — the spec's name
    from plugins.installed.agentic_checkout.views import _get_cart  # noqa: PLC0415

    try:
        uuid.UUID(str(id))
    except ValueError:
        return ToolResult(output=_not_found())
    cart = _get_cart(str(id))
    return ToolResult(output=_not_found() if cart is None else _cart_out(cart))


def _visitor_cart(request: HttpRequest):
    """The cart this browser already has: the one its session names (as the cart
    page and checkout read it), else a signed-in shopper's own."""
    from plugins.installed.orders.models import Cart  # noqa: PLC0415

    cart_id = request.session.get('cart_id')
    if cart_id:
        try:
            found = Cart.objects.filter(id=cart_id).first()
        except (ValueError, ValidationError):
            found = None
        if found is not None and (
            found.customer_id is None or found.customer_id == request.user.pk
        ):
            return found
    if request.user.is_authenticated:
        return Cart.objects.filter(customer=request.user).first()
    return None


def _currencies(cart) -> set[str]:
    return set(cart.items.values_list('unit_price_currency', flat=True))


@require_GET
def continue_cart(request: HttpRequest, token: str):
    """GET /acp/continue/<token>/ — the agent's cart becomes the visitor's, once."""
    from django.db import transaction  # noqa: PLC0415

    from plugins.installed.orders.models import Cart  # noqa: PLC0415
    from plugins.installed.orders.services import merge_carts, reprice_for_customer  # noqa: PLC0415

    to_cart = HttpResponseRedirect(reverse('storefront:cart'))
    try:
        cart_id = signing.TimestampSigner(salt=SALT).unsign(
            token, max_age=timedelta(minutes=_ttl_minutes())
        )
    except signing.BadSignature:
        cart_id = None
    if not request.session.session_key:
        request.session.save()
    with transaction.atomic():
        cart = (
            Cart.objects.select_for_update().filter(id=cart_id, metadata__acp_session=True).first()
            if cart_id
            else None
        )
        if cart is None:
            flash.info(request, 'That cart link has been used already, or it has expired.')
            return to_cart
        mine = _visitor_cart(request)
        if mine is not None and mine.pk != cart.pk:
            theirs, incoming = _currencies(mine), _currencies(cart)
            if theirs and incoming and theirs != incoming:
                # A cart holds one currency (CartService.add_item); the link stays
                # good, so the shopper can empty their cart and open it again.
                flash.error(
                    request,
                    'Your cart is priced in another currency, so these products were not '
                    'added. Empty your cart and open the link again.',
                )
                return to_cart
        if request.user.is_authenticated:
            # The agent's lines hold the public price; a signed-in shopper pays theirs.
            reprice_for_customer(cart, request.user)
        meta = {k: v for k, v in (cart.metadata or {}).items() if not k.startswith('acp_')}
        cart.metadata = {**meta, 'handed_over_from': meta.get('source', 'agent')}
        if mine is not None:
            cart.save(update_fields=['metadata', 'updated_at'])
            kept = merge_carts(source_cart=cart, target_cart=mine)
        elif request.user.is_authenticated:
            cart.customer = request.user
            cart.save(update_fields=['metadata', 'customer', 'updated_at'])
            kept = cart
        else:
            cart.session_key = request.session.session_key
            cart.save(update_fields=['metadata', 'session_key', 'updated_at'])
            kept = cart
    # The cart page and checkout find a browser's cart by this key.
    request.session['cart_id'] = str(kept.pk)
    return to_cart
