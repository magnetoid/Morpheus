"""Order-side agent tools (search/get + refunds + RMA + write ops).

The read tools (orders.search / orders.get) and the write tools
(orders.update_status / orders.cancel / orders.add_note / orders.refund) were
migrated here from core/assistant/tools/{ecommerce,ecommerce_writes,admin_ops}.py
so the Order model queries live in the plugin that owns them (core-boundary
ratchet). Tool names/scopes/gates are unchanged — Linda sources them by name
from the agent registry, so her prompts/skills keep resolving, and the shared
confirm/staging/hard-gate helpers stay in core (imported below; plugin→core is
the allowed direction).
"""

from __future__ import annotations

import math
from datetime import timedelta
from decimal import Decimal

from djmoney.money import Money

from core.agents.guardrails import max_refund_value

# Shared write-gate helpers stay in core (imported by metafields/cms/workflows
# too); plugin→core is the allowed import direction, so this is not a leak.
from core.assistant.tools.ecommerce_writes import (
    _is_staged,
    _obj_ref,
    _require_confirmed,
    _require_hard_gate,
    _stage,
)
from morpheus.core import ToolError, ToolResult, tool
from morpheus.core import money_str as _money_str

# Cap for nested collections in orders.get so a pathological (e.g. bulk B2B)
# order can't dump hundreds of line rows into the model context; the untruncated
# total is reported alongside so the agent knows there's more.
_NESTED_CAP = 50

# Target status → the Order FSM transition method that reaches it. Statuses with
# no entry (e.g. 'refunded', 'pending') aren't reachable via a status poke —
# refunds route through the refund service.
_ORDER_TRANSITIONS = {
    'confirmed': 'confirm',
    'processing': 'process',
    'fulfilled': 'fulfill',
    'shipped': 'ship',
    'delivered': 'deliver',
    'cancelled': 'cancel',
}


@tool(
    name='orders.search',
    description=(
        'Search orders. Filter by status (pending/confirmed/processing/'
        'fulfilled/shipped/delivered/cancelled/refunded), date range '
        '(days_back), customer email substring, or order_number prefix. '
        '`waiting` lists what waits for the merchant instead: to_ship, '
        'payment_to_confirm or refund_due, oldest first. '
        'Returns up to `limit` orders, newest first.'
    ),
    scopes=['system.read'],
    schema={
        'type': 'object',
        'properties': {
            'status': {'type': 'string'},
            'waiting': {'type': 'string', 'enum': ['to_ship', 'payment_to_confirm', 'refund_due']},
            'days_back': {'type': 'integer', 'minimum': 1, 'maximum': 365},
            'email': {'type': 'string'},
            'order_number': {'type': 'string'},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 20},
        },
    },
)
def orders_search_tool(
    *,
    status: str = '',
    waiting: str = '',
    days_back: int = 0,
    email: str = '',
    order_number: str = '',
    limit: int = 20,
) -> ToolResult:
    from django.utils import timezone

    from plugins.installed.orders import todo
    from plugins.installed.orders.models import Order

    qs = Order.objects.select_related('customer').all()
    if waiting:
        rules = {
            'to_ship': todo.to_ship,
            'payment_to_confirm': todo.payment_to_confirm,
            'refund_due': todo.refund_due,
        }
        if waiting not in rules:
            raise ToolError(f'waiting must be one of {", ".join(rules)}')
        qs = rules[waiting](qs)
    if status:
        qs = qs.filter(status=status)
    if days_back:
        qs = qs.filter(placed_at__gte=timezone.now() - timedelta(days=int(days_back)))
    if email:
        qs = qs.filter(email__icontains=email)
    if order_number:
        qs = qs.filter(order_number__icontains=order_number)
    # Total matching the filters — counted BEFORE the limit, so the agent
    # reports the real match count (e.g. 859), not the page size. The old
    # `count: len(rows)` undercounted to the page limit, mirroring the same
    # bug catalog/agent_tools.py already fixed for products.search.
    total = qs.count()
    page = qs.order_by('placed_at' if waiting else '-placed_at')[
        : max(1, min(int(limit or 20), 50))
    ]
    rows = [
        {
            'order_number': o.order_number,
            'status': o.status,
            'payment_status': getattr(o, 'payment_status', ''),
            'total': _money_str(getattr(o, 'total', None)),
            'currency': str(getattr(getattr(o, 'total', None), 'currency', '')),
            'email': o.email or getattr(o.customer, 'email', '') if o.customer_id else o.email,
            'placed_at': o.placed_at.isoformat() if o.placed_at else '',
        }
        for o in page
    ]
    return ToolResult(
        output={'orders': rows, 'returned': len(rows), 'total': total},
        display=f'{len(rows)} of {total} order(s)',
    )


@tool(
    name='orders.get',
    description=(
        'Fetch a single order by `order_number` with line items, '
        'refunds, fulfillments, and customer info.'
    ),
    scopes=['system.read'],
    schema={
        'type': 'object',
        'properties': {'order_number': {'type': 'string'}},
        'required': ['order_number'],
    },
)
def orders_get_tool(*, order_number: str) -> ToolResult:
    from plugins.installed.orders.models import Order

    try:
        o = (
            Order.objects.select_related('customer')
            .prefetch_related('items', 'refunds', 'fulfillments')
            .get(order_number=order_number)
        )
    except Order.DoesNotExist:
        raise ToolError(f'order not found: {order_number}')  # noqa: B904
    _all_items = list(o.items.all())
    items = [
        {
            'name': i.product_name,
            'sku': i.sku,
            'product_id': str(i.product_id or ''),
            'quantity': i.quantity,
            'unit_price': _money_str(i.unit_price),
            'total_price': _money_str(i.total_price),
            'fulfilled_quantity': getattr(i, 'fulfilled_quantity', 0),
        }
        for i in _all_items[:_NESTED_CAP]
    ]
    refunds = [
        {
            'amount': _money_str(getattr(r, 'amount', None)),
            'reason': getattr(r, 'reason', ''),
            'created_at': r.created_at.isoformat() if getattr(r, 'created_at', None) else '',
        }
        for r in (getattr(o, 'refunds', None).all() if hasattr(o, 'refunds') else [])
    ]
    fulfillments = [
        {
            # The parcel id shipping.buy_label takes; a Fulfillment has `status`
            # (it never had `state`, so this read '' until v0.154.0).
            'id': str(f.pk),
            'status': f.status,
            'tracking_number': getattr(f, 'tracking_number', ''),
            'carrier': getattr(f, 'carrier', ''),
            'created_at': f.created_at.isoformat() if getattr(f, 'created_at', None) else '',
        }
        for f in (getattr(o, 'fulfillments', None).all() if hasattr(o, 'fulfillments') else [])
    ]
    return ToolResult(
        output={
            'order_number': o.order_number,
            'status': o.status,
            'payment_status': getattr(o, 'payment_status', ''),
            'total': _money_str(getattr(o, 'total', None)),
            'subtotal': _money_str(getattr(o, 'subtotal', None)),
            'tax': _money_str(getattr(o, 'tax', None)),
            'shipping': _money_str(getattr(o, 'shipping', None)),
            'discount': _money_str(getattr(o, 'discount', None)),
            'currency': str(getattr(getattr(o, 'total', None), 'currency', '')),
            'email': o.email or (o.customer.email if o.customer_id else ''),
            'customer_id': str(o.customer_id) if o.customer_id else '',
            'placed_at': o.placed_at.isoformat() if o.placed_at else '',
            # What the shopper wrote at checkout (core/checkout_fields.py); an Order
            # has no ``notes`` field, so this was always empty before v0.168.0.
            'notes': o.customer_notes or '',
            'gift_message': o.gift_message,
            'terms_accepted': bool((o.metadata or {}).get('terms_accepted')),
            'items': items,
            'items_total': len(_all_items),
            'refunds': refunds,
            'fulfillments': fulfillments,
        }
    )


@tool(
    name='orders.documents',
    description=(
        'Links to the printable invoice and packing slip of one order, by '
        '`order_number`, for the merchant to open and print (or save as PDF). '
        'Both pages need a staff sign-in.'
    ),
    scopes=['orders.read'],
    schema={
        'type': 'object',
        'properties': {'order_number': {'type': 'string'}},
        'required': ['order_number'],
    },
)
def orders_documents_tool(*, order_number: str) -> ToolResult:
    from django.urls import reverse  # noqa: PLC0415

    from core.utils.site import absolutize  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    if not Order.objects.filter(order_number=order_number).exists():
        raise ToolError(f'order not found: {order_number}')
    args = {'order_number': order_number}
    return ToolResult(
        output={
            'order_number': order_number,
            'invoice_url': absolutize(reverse('admin_dashboard:order_invoice', kwargs=args)),
            'packing_slip_url': absolutize(
                reverse('admin_dashboard:order_packing_slip', kwargs=args)
            ),
        },
        display=f'invoice and packing slip for #{order_number}',
    )


@tool(
    name='orders.refund',
    description=(
        'Refund all or part of an order through the payment provider. MONEY '
        'OPERATION — after the user approves, pass confirmed=True, '
        'hard_gate_ack="YES", and echo=<the order number typed back>. Omit '
        '`amount` for a full refund.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'order_number': {'type': 'string'},
            'amount': {'type': 'number', 'description': 'Refund amount; omit for full refund.'},
            'reason': {
                'type': 'string',
                'enum': [
                    'customer_request',
                    'defective',
                    'not_as_described',
                    'wrong_item',
                    'other',
                ],
                'default': 'customer_request',
            },
            'notes': {'type': 'string', 'default': ''},
            'settle': {
                'type': 'string',
                'enum': ['', 'store_credit', 'external'],
                'description': (
                    "How it is paid back: '' through the payment the customer used, "
                    "'store_credit' into their store credit, 'external' already paid "
                    'back outside the store. Leave it out for the store default (an '
                    "order paid by cash on delivery or bank transfer follows orders' "
                    'offline_refund_default).'
                ),
            },
            'confirmed': {'type': 'boolean', 'default': False},
            'hard_gate_ack': {'type': 'string', 'default': ''},
            'echo': {'type': 'string', 'default': ''},
        },
        'required': ['order_number'],
    },
    requires_approval=True,
)
def refund_order_tool(  # noqa: PLR0913
    *,
    order_number: str,
    amount: float | None = None,
    reason: str = 'customer_request',
    notes: str = '',
    settle: str | None = None,
    confirmed: bool = False,
    hard_gate_ack: str = '',
    echo: str = '',
) -> ToolResult:
    # Money op: two-step confirm + hard gate (ack + echo the order number back).
    # Migrated from core admin_ops.py with the gate intact — a refund must keep
    # its audit trail (record_ai_decision fires inside _require_hard_gate).
    _require_confirmed(confirmed)
    _require_hard_gate(hard_gate_ack=hard_gate_ack, target_name=order_number, echo=echo)
    from plugins.installed.orders.models import Order
    from plugins.installed.orders.refunds import RefundService, default_settle

    order = Order.objects.filter(order_number=order_number).first()
    if order is None:
        raise ToolError(f'unknown order: {order_number}')
    refund_amount = (
        order.total
        if amount is None
        else Money(
            Decimal(str(amount)),
            str(order.total.currency),
        )
    )
    # Merchant guardrail — refuse a refund above the per-action cap (Settings →
    # Agent guardrails). Guard the RESOLVED amount (order.total on a full refund,
    # not the raw `amount` kwarg which is None then); compare the Decimal and
    # surface the currency (the cap is a bare number in store currency).
    # 0/unset = no cap. Runs after the hard gate (audit row already written) and
    # before RefundService.process, so a breach charges nothing.
    cap = max_refund_value()
    if cap and refund_amount.amount > Decimal(str(cap)):
        raise ToolError(
            f'refund of {refund_amount} exceeds the {cap:g} {refund_amount.currency} '
            f'per-refund cap; lower the amount or raise the cap in '
            f'Settings → Agent guardrails'
        )
    try:
        refund = RefundService.process(
            order=order,
            amount=refund_amount,
            reason=reason,
            notes=notes,
            settle=default_settle(order) if settle is None else settle,
        )
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    return ToolResult(
        output={
            'refund_id': str(refund.id),
            'order_number': order.order_number,
            'amount': str(refund.amount.amount),
            'currency': str(refund.amount.currency),
            'processed': getattr(refund, 'is_processed', None),
        },
        display=f'Refunded {refund_amount} on order #{order.order_number}.',
    )


@tool(
    name='orders.update_status',
    description=(
        'Transition an order to a new status along its lifecycle. Pass '
        '`order_number`, `status` (one of: confirmed, processing, fulfilled, '
        'shipped, delivered, cancelled), and `confirmed=True` after the user '
        'has approved. Refunds route through the refund flow, not here.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'order_number': {'type': 'string'},
            'status': {'type': 'string'},
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['order_number', 'status'],
    },
    requires_approval=True,
    supports_staging=True,
)
def orders_update_status_tool(
    *, order_number: str, status: str, confirmed: bool = False, context: dict | None = None
) -> ToolResult:
    staged = _is_staged(context)
    if not staged:
        _require_confirmed(confirmed)
    from plugins.installed.orders.models import Order

    try:
        o = Order.objects.get(order_number=order_number)
    except Order.DoesNotExist:
        raise ToolError(f'order not found: {order_number}')  # noqa: B904
    prev = o.status
    if staged:
        if status == 'cancelled':
            _check_cancel_refund_cap(o)
        return _stage(
            context=context,
            tool_name='orders.update_status',
            kind='order.update',
            title=f'Order #{order_number}: {prev} → {status}',
            summary=f'Set order #{order_number} status from {prev!r} to {status!r}.'
            + (' ' + _cancel_money_sentence(o) if status == 'cancelled' else ''),
            changes=[{'object': _obj_ref(o), 'field': 'status', 'old': prev, 'new': status}],
            target=o,
        )
    if status == 'cancelled':
        # Cancelling settles the payment too: the same rule as orders.cancel.
        return _cancel_result(o, reason='Cancelled by Assistant', context=context)
    # Order.status is a protected FSMField — direct assignment raises. Go through
    # the transition method, which validates the move and logs the OrderEvent /
    # runs side-effects a bare assign skips.
    transition_name = _ORDER_TRANSITIONS.get(status)
    if transition_name is None:
        raise ToolError(
            f'unsupported target status {status!r}; allowed: ' + ', '.join(_ORDER_TRANSITIONS)
        )
    try:
        from django_fsm import TransitionNotAllowed
    except Exception:  # noqa: BLE001 — degraded boot without django-fsm
        TransitionNotAllowed = Exception  # type: ignore[assignment,misc]
    try:
        getattr(o, transition_name)()
        o.save()
    except TransitionNotAllowed as e:
        raise ToolError(f'cannot move order #{order_number} from {prev} to {status}') from e
    except Exception as e:  # noqa: BLE001
        raise ToolError(f'save failed: {e}') from e
    return ToolResult(
        output={'order_number': order_number, 'previous_status': prev, 'new_status': status},
        display=f'#{order_number}: {prev} → {status}',
    )


@tool(
    name='orders.cancel',
    description=(
        'Cancel an order before any parcel of it is sent (one sent is a return) and '
        'record the reason. What happens to its payment follows the store setting '
        'orders.staff_cancel_refund: kept for a separate refund (orders.refund), or '
        'paid back, never over the per-refund cap; a held card payment is released. '
        'The result says which. Requires `confirmed=True`.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'order_number': {'type': 'string'},
            'reason': {'type': 'string'},
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['order_number'],
    },
    requires_approval=True,
    supports_staging=True,
)
def orders_cancel_tool(
    *, order_number: str, reason: str = '', confirmed: bool = False, context: dict | None = None
) -> ToolResult:
    staged = _is_staged(context)
    if not staged:
        _require_confirmed(confirmed)
    from plugins.installed.orders.models import Order

    try:
        o = Order.objects.get(order_number=order_number)
    except Order.DoesNotExist:
        raise ToolError(f'order not found: {order_number}')  # noqa: B904
    prev = o.status
    if staged:
        from plugins.installed.orders.cancellation import preview

        if not preview(o)['allowed']:
            raise ToolError(f'cannot cancel order #{order_number} (status {prev})')
        _check_cancel_refund_cap(o)
        return _stage(
            context=context,
            tool_name='orders.cancel',
            kind='order.cancel',
            title=f'Cancel order #{order_number}',
            summary=(reason.strip() or f'Cancel order #{order_number} (status {prev!r}).')
            + ' '
            + _cancel_money_sentence(o),
            changes=[{'object': _obj_ref(o), 'field': 'status', 'old': prev, 'new': 'cancelled'}],
            target=o,
        )
    return _cancel_result(
        o, reason=f'Assistant: {reason}' if reason else 'Cancelled by Assistant', context=context
    )


def _check_cancel_refund_cap(order) -> None:
    """A cancel that pays money back is a refund: the agents' per-refund cap
    (Settings → Agent guardrails) applies before anything is cancelled, as in
    orders.refund. A cap of 0 means none."""
    from plugins.installed.orders.cancellation import preview

    refund = preview(order)['refund']
    cap = max_refund_value()
    if refund is not None and cap and refund.amount > Decimal(str(cap)):
        raise ToolError(
            f'cancelling order #{order.order_number} would pay back {refund}, over the '
            f'{cap:g} {refund.currency} per-refund cap; cancel it from the order page '
            f'or raise the cap in Settings → Agent guardrails'
        )


def _cancel_money_sentence(order) -> str:
    """What a cancel would do with the payment, for a staged proposal."""
    from plugins.installed.orders.cancellation import preview

    plan = preview(order)
    if plan['refund'] is not None:
        return f'It will pay back {plan["refund"]}.'
    return plan['note']


def _cancel_result(order, *, reason: str, context: dict | None) -> ToolResult:
    """Cancel through orders' one cancel rule (orders.cancellation)."""
    from plugins.installed.orders.cancellation import CancelRefused, cancel_with_refund

    prev = order.status
    user = (context or {}).get('user')
    _check_cancel_refund_cap(order)
    try:
        result = cancel_with_refund(order, reason=reason, actor=user)
    except CancelRefused as e:
        raise ToolError(str(e)) from e
    refund = result.refund
    return ToolResult(
        output={
            'order_number': order.order_number,
            'previous_status': prev,
            'new_status': 'cancelled',
            'reason': reason,
            'refund': (
                {
                    'amount': str(refund.amount.amount),
                    'currency': str(refund.amount.currency),
                    'paid_back': bool(refund.is_processed),
                }
                if refund is not None
                else None
            ),
            'refund_state': result.refund_state,
            'money': result.note,
        },
        display=f'#{order.order_number} cancelled. {result.note}'.strip(),
    )


@tool(
    name='orders.add_note',
    description=(
        'Append a note to an order (visible to staff, not the customer). Requires `confirmed=True`.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'order_number': {'type': 'string'},
            'note': {'type': 'string'},
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['order_number', 'note'],
    },
    requires_approval=True,
    supports_staging=True,
)
def orders_add_note_tool(
    *, order_number: str, note: str, confirmed: bool = False, context: dict | None = None
) -> ToolResult:
    staged = _is_staged(context)
    if not staged:
        _require_confirmed(confirmed)
    from plugins.installed.orders.models import Order

    if not note.strip():
        raise ToolError('note cannot be empty')
    try:
        o = Order.objects.get(order_number=order_number)
    except Order.DoesNotExist:
        raise ToolError(f'order not found: {order_number}')  # noqa: B904
    # Staff notes: Order has no `notes` field, and writing one failed every call.
    old_raw = o.staff_notes or ''
    existing = old_raw.strip()
    sep = '\n\n' if existing else ''
    if staged:
        return _stage(
            context=context,
            tool_name='orders.add_note',
            kind='order.note',
            title=f'Add note to order #{order_number}',
            summary=f'Append a staff note to order #{order_number}.',
            changes=[
                {
                    'object': _obj_ref(o),
                    'field': 'staff_notes',
                    'old': old_raw,
                    'new': f'{existing}{sep}{note.strip()}',
                }
            ],
            target=o,
        )
    o.staff_notes = f'{existing}{sep}{note.strip()}'
    o.save(update_fields=['staff_notes', 'updated_at'])
    return ToolResult(
        output={'order_number': order_number, 'appended': True},
        display=f'note added to #{order_number}',
    )


@tool(
    name='returns.list',
    description='List recent return requests, optionally filtered by state.',
    scopes=['orders.read'],
    schema={
        'type': 'object',
        'properties': {
            'state': {
                'type': 'string',
                'enum': [
                    'requested',
                    'approved',
                    'rejected',
                    'received',
                    'refunded',
                    'cancelled',
                ],
            },
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 20},
        },
    },
)
def list_returns_tool(*, state: str = '', limit: int = 20) -> ToolResult:
    from plugins.installed.orders.refunds import ReturnRequest

    qs = ReturnRequest.objects.all().order_by('-created_at')
    if state:
        qs = qs.filter(state=state)
    rows = list(qs[: max(1, min(int(limit or 20), 50))])
    return ToolResult(
        output={
            'returns': [
                {
                    'rma': r.rma_number,
                    'order': r.order.order_number,
                    'state': r.state,
                    'reason': r.reason,
                    'item_count': len(r.items or []),
                    'created_at': r.created_at.isoformat(),
                }
                for r in rows
            ],
        }
    )


@tool(
    name='returns.approve',
    description='Approve a return request and quote a refund amount.',
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'rma_number': {'type': 'string'},
            'refund_amount': {
                'type': 'number',
                'exclusiveMinimum': 0,
                'description': 'Optional override of computed amount.',
            },
        },
        'required': ['rma_number'],
    },
    requires_approval=True,
)
def approve_return_tool(
    *, rma_number: str, refund_amount: float | None = None, context=None
) -> ToolResult:
    from plugins.installed.orders.refunds import ReturnService

    rr = _find_return(rma_number)
    money = None
    if refund_amount is not None:
        if not math.isfinite(refund_amount):
            raise ToolError('the refund must be an amount')
        total = rr.order.total
        money = Money(Decimal(str(refund_amount)).quantize(Decimal('0.01')), total.currency)
        if not 0 < money.amount <= total.amount:
            raise ToolError(f'the refund must be more than 0 and at most {total}')
    try:
        rr = ReturnService.approve(rr, decided_by=(context or {}).get('user'), refund_amount=money)
    except ValueError as e:
        raise ToolError(str(e)) from None
    return ToolResult(output=_return_row(rr), display=f'Approved {rr.rma_number}')


def _find_return(rma_number: str):
    from plugins.installed.orders.refunds import ReturnRequest

    rr = (
        ReturnRequest.objects.select_related('order', 'order__customer')
        .filter(rma_number__iexact=(rma_number or '').strip())
        .first()
    )
    if rr is None:
        raise ToolError(f'No RMA: {rma_number}')
    return rr


def _return_resolution(rr) -> dict | None:
    """What the customer asked for (RETURN_RESOLUTION), while an app knows it."""
    from morpheus.core import MorpheusEvents, hook_registry

    found = hook_registry.filter(MorpheusEvents.RETURN_RESOLUTION, None, return_request=rr)
    return found if isinstance(found, dict) and found.get('outcome') else None


def _return_row(rr) -> dict:
    items = {str(i.pk): i for i in rr.order.items.all()}
    lines = []
    for entry in rr.items or []:
        item = items.get(str(entry.get('order_item_id', '')))
        if item is not None:
            lines.append(
                {'product': item.product_name, 'sku': item.sku, 'quantity': entry.get('quantity')}
            )
    wanted = _return_resolution(rr)
    return {
        'rma': rr.rma_number,
        'order': rr.order.order_number,
        'state': rr.state,
        'reason': rr.get_reason_display(),
        'customer_note': rr.customer_note,
        'staff_note': rr.staff_note,
        'lines': lines,
        'refund_amount': str(rr.refund_amount) if rr.refund_amount else None,
        'customer_wants': wanted['outcome'] if wanted else None,
        'fees': {k: str(v) for k, v in (wanted.get('fees') or {}).items()} if wanted else {},
    }


@tool(
    name='returns.get',
    description=(
        'One return: its goods, why, what the customer wants (refund, store credit or '
        'another edition), the fee for each, and what would be paid back.'
    ),
    scopes=['orders.read'],
    schema={
        'type': 'object',
        'properties': {'rma_number': {'type': 'string'}},
        'required': ['rma_number'],
    },
)
def get_return_tool(*, rma_number: str) -> ToolResult:
    return ToolResult(output=_return_row(_find_return(rma_number)))


@tool(
    name='returns.reject',
    description=(
        'Turn down a requested return. The customer is emailed, with the note if you give one.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'rma_number': {'type': 'string'},
            'note': {'type': 'string', 'description': 'Why, in words the customer will read.'},
        },
        'required': ['rma_number'],
    },
    requires_approval=True,
)
def reject_return_tool(*, rma_number: str, note: str = '', context=None) -> ToolResult:
    from plugins.installed.orders.refunds import ReturnService

    rr = _find_return(rma_number)
    try:
        rr = ReturnService.reject(
            rr, decided_by=(context or {}).get('user'), staff_note=note[:2000]
        )
    except ValueError as e:
        raise ToolError(str(e)) from None
    return ToolResult(output=_return_row(rr), display=f'Turned down {rr.rma_number}')


@tool(
    name='returns.close',
    description=(
        'Close an approved return once its goods have arrived: pay it back through the '
        "order's payment (refund), as store credit, or send the edition the customer asked "
        'for (exchange). MONEY OPERATION. Leave outcome out for what the customer asked for, '
        "and fee out for the store's own return or exchange fee."
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'rma_number': {'type': 'string'},
            'outcome': {'type': 'string', 'enum': ['refund', 'store_credit', 'exchange']},
            'fee': {'type': 'number', 'minimum': 0},
        },
        'required': ['rma_number'],
    },
    requires_approval=True,
)
def close_return_tool(
    *, rma_number: str, outcome: str = '', fee: float | None = None, context=None
) -> ToolResult:
    from plugins.installed.orders.refunds import ReturnService

    rr = _find_return(rma_number)
    wanted = _return_resolution(rr)
    outcome = outcome or (wanted['outcome'] if wanted else 'refund')
    exchange = (wanted or {}).get('exchange') or []
    if outcome == 'exchange' and not exchange:
        raise ToolError('this return has no exchange to send; close it as a refund or credit')
    currency = str(rr.order.total.currency)
    if fee is None:
        charge = ((wanted or {}).get('fees') or {}).get(outcome) or Money(0, currency)
    else:
        # The runtime does not check the schema's minimum, and a fee below 0 would
        # pay back more than was approved.
        if not math.isfinite(fee) or fee < 0:
            raise ToolError('the fee must be 0 or more')
        charge = Money(Decimal(str(fee)).quantize(Decimal('0.01')), currency)
    amount = rr.refund_amount
    if amount is None or amount.amount <= 0:
        amount = ReturnService._compute_refund(rr)
    cap = max_refund_value()
    # An exchange that cannot be made is refunded in full, without the fee.
    most = amount.amount if outcome == 'exchange' else amount.amount - charge.amount
    if cap and most > Decimal(str(cap)):
        raise ToolError(
            f'closing {rr.rma_number} could pay back {Money(most, currency)}, over the {cap:g} '
            f'{currency} per-refund cap; close it on the return page or raise the cap in '
            'Settings → Agent guardrails'
        )
    try:
        rr = ReturnService.close(
            rr,
            outcome=outcome,
            actor=(context or {}).get('user'),
            exchange=exchange if outcome == 'exchange' else None,
            fee=charge,
        )
    except ValueError as e:
        raise ToolError(str(e)) from None
    row = _return_row(rr)
    row['refund'] = (
        {'amount': str(rr.refund.amount), 'paid_back': rr.refund.is_processed}
        if rr.refund
        else None
    )
    waiting = rr.refund is not None and not rr.refund.is_processed
    return ToolResult(
        output=row,
        display=f'Closed {rr.rma_number}'
        + ('; the refund still has to be paid by hand' if waiting else ''),
    )


@tool(
    name='orders.mark_paid',
    description=(
        'Record that an order was paid outside the store: cash on delivery, a bank transfer, '
        'cash. Downloads go out and the customer gets the payment email. Never for a card '
        'payment that is held (payments.capture charges it).'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {'order_number': {'type': 'string'}},
        'required': ['order_number'],
    },
    requires_approval=True,
)
def orders_mark_paid_tool(*, order_number: str) -> ToolResult:
    from plugins.installed.orders.models import Order
    from plugins.installed.orders.services import mark_paid_by_hand

    order = Order.objects.filter(order_number=order_number).first()
    if order is None:
        raise ToolError(f'order not found: {order_number}')
    if order.status in ('cancelled', 'refunded'):
        raise ToolError(f'order #{order_number} is {order.status}')
    if order.payment_status == 'authorized':
        raise ToolError('this card payment is held, not charged: use payments.capture')
    if not mark_paid_by_hand(order, message='Marked paid by Linda'):
        raise ToolError(f'order #{order_number} is already paid, or was refunded')
    return ToolResult(
        output={'order_number': order_number, 'payment_status': 'paid', 'total': str(order.total)},
        display=f'#{order_number} marked paid',
    )


@tool(
    name='orders.set_tracking',
    description=(
        "Set an order's tracking number, and how it is sent, without sending a parcel. To "
        'send goods use orders.fulfill_lines.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'order_number': {'type': 'string'},
            'tracking_number': {'type': 'string'},
            'shipping_method': {'type': 'string'},
        },
        'required': ['order_number', 'tracking_number'],
    },
)
def orders_set_tracking_tool(
    *, order_number: str, tracking_number: str, shipping_method: str = ''
) -> ToolResult:
    from plugins.installed.orders.models import Order

    order = Order.objects.filter(order_number=order_number).first()
    if order is None:
        raise ToolError(f'order not found: {order_number}')
    order.tracking_number = tracking_number.strip()[:200]
    if shipping_method.strip():
        order.shipping_method = shipping_method.strip()[:100]
    order.save(update_fields=['tracking_number', 'shipping_method', 'updated_at'])
    order.log_event('TRACKING_UPDATED', message=order.tracking_number)
    return ToolResult(
        output={'order_number': order_number, 'tracking_number': order.tracking_number},
        display=f'#{order_number}: tracking saved',
    )


# ── Analytics (order-derived) ───────────────────────────────────────────────
# analytics.summary / analytics.top_products were migrated here from
# core/assistant/tools/ecommerce.py: they aggregate the Order / OrderItem models,
# so the orders plugin is their correct home. Since v0.55.0 orders is the SOLE
# owner of both names (agent_core's weaker top_products twin was deleted; the
# analytics plugin's rollup-based pair is analytics.traffic_summary /
# analytics.top_viewed_products).


def _currency_label(currencies: list[str]) -> str:
    """One currency code, or a warning when the summed orders mix currencies."""
    if len(currencies) == 1:
        return currencies[0]
    if currencies:
        return f'mixed ({", ".join(currencies)}): totals add different currencies'
    return ''


@tool(
    name='analytics.summary',
    description=(
        'Sales summary for the last `days_back` days: revenue (orders placed and '
        'not cancelled, after refunds), orders, AOV, new customers. Default 7 days. '
        'Use this before drilling '
        'into specifics — gives the LLM the right framing.'
    ),
    scopes=['system.read'],
    schema={
        'type': 'object',
        'properties': {
            'days_back': {'type': 'integer', 'minimum': 1, 'maximum': 365, 'default': 7},
        },
    },
)
def analytics_summary_tool(*, days_back: int = 7) -> ToolResult:
    from django.contrib.auth import get_user_model
    from django.utils import timezone

    from plugins.installed.orders.models import Order
    from plugins.installed.orders.reports import net_sales

    days = max(1, min(int(days_back or 7), 365))
    since = timezone.now() - timedelta(days=days)
    prev_since = since - timedelta(days=days)
    # One rule for every sales figure (orders.reports): cancelled and unpaid
    # orders left at checkout are out, refunds are netted.
    cur = net_sales(Order.objects.filter(placed_at__gte=since))
    prev = net_sales(Order.objects.filter(placed_at__gte=prev_since, placed_at__lt=since))
    cur_count, cur_rev = cur.orders, cur.net
    prev_count, prev_rev = prev.orders, prev.net
    aov = (cur_rev / cur_count).quantize(Decimal('0.01')) if cur_count else Decimal('0')
    currencies = sorted({c for c in (cur.currency, prev.currency) if c} | set(cur.others))
    User = get_user_model()
    new_customers = User.objects.filter(date_joined__gte=since).count()

    def pct(now, before):
        if not before:
            return None
        return float(
            ((Decimal(now) - Decimal(before)) / Decimal(before) * Decimal('100')).quantize(
                Decimal('0.01')
            )
        )

    return ToolResult(
        output={
            'window_days': days,
            'orders': cur_count,
            'orders_prev': prev_count,
            'orders_pct_change': pct(cur_count, prev_count),
            'revenue': str(cur_rev),
            'revenue_prev': str(prev_rev),
            'revenue_pct_change': pct(cur_rev, prev_rev),
            'avg_order_value': str(aov),
            # Amounts above carry no symbol; without this the model guessed one
            # ($ in one answer, € in the next).
            'currency': _currency_label(currencies),
            'new_customers': new_customers,
        }
    )


@tool(
    name='analytics.top_products',
    description=(
        'Top-N products by revenue or units sold over the last `days_back` '
        'days. Default 30 days, sort by revenue.'
    ),
    scopes=['system.read'],
    schema={
        'type': 'object',
        'properties': {
            'days_back': {'type': 'integer', 'minimum': 1, 'maximum': 365, 'default': 30},
            'by': {'type': 'string', 'enum': ['revenue', 'units'], 'default': 'revenue'},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 10},
        },
    },
)
def analytics_top_products_tool(
    *, days_back: int = 30, by: str = 'revenue', limit: int = 10
) -> ToolResult:
    from django.db.models import Sum
    from django.utils import timezone

    from plugins.installed.orders.models import OrderItem

    days = max(1, min(int(days_back or 30), 365))
    since = timezone.now() - timedelta(days=days)
    qs = (
        OrderItem.objects.filter(order__placed_at__gte=since)
        .values('product_id', 'product_name')
        .annotate(units=Sum('quantity'), revenue=Sum('total_price'))
    )
    sort_key = '-revenue' if by != 'units' else '-units'
    qs = qs.order_by(sort_key)[: max(1, min(int(limit or 10), 50))]
    rows = [
        {
            'product_id': str(r['product_id']) if r['product_id'] else '',
            'name': r['product_name'] or '',
            'units': int(r['units'] or 0),
            'revenue': str(r['revenue'] or 0),
        }
        for r in qs
    ]
    currencies = sorted(
        set(
            OrderItem.objects.filter(order__placed_at__gte=since).values_list(
                'total_price_currency', flat=True
            )
        )
    )
    return ToolResult(
        output={
            'window_days': days,
            'sort': by,
            'currency': _currency_label(currencies),
            'products': rows,
        },
        display=f'top {len(rows)} by {by}',
    )


@tool(
    name='orders.fulfill_lines',
    description=(
        'Ship a parcel of an order: the units in it (by SKU, or every unit still '
        'open when `lines` is empty) and its tracking. The parcel that completes the '
        'order marks it shipped; the buyer is emailed about each parcel. Downloads '
        'are never in a parcel: they reach the buyer by themselves.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'order_number': {'type': 'string'},
            'lines': {
                'type': 'array',
                'description': 'Units per line, e.g. [{"sku": "MUG-1", "quantity": 2}]. '
                'Empty: every unit still open.',
                'items': {
                    'type': 'object',
                    'properties': {
                        'sku': {'type': 'string'},
                        'quantity': {'type': 'integer', 'minimum': 1},
                    },
                    'required': ['sku', 'quantity'],
                },
            },
            'tracking_number': {'type': 'string'},
            'tracking_url': {'type': 'string'},
            'carrier': {'type': 'string'},
            'mark_shipped': {
                'type': 'boolean',
                'description': (
                    'When this parcel completes the order, mark it shipped (true) or '
                    "fulfilled (false). Leave it out for the store's setting."
                ),
            },
        },
        'required': ['order_number'],
    },
    requires_approval=True,
)
def orders_fulfill_lines_tool(  # noqa: PLR0913
    *,
    order_number: str,
    lines: list | None = None,
    tracking_number: str = '',
    tracking_url: str = '',
    carrier: str = '',
    mark_shipped: bool | None = None,
) -> ToolResult:
    from plugins.installed.orders.fulfilment import (
        FulfilmentError,
        create_fulfillment,
        marks_shipped_default,
        open_lines,
    )
    from plugins.installed.orders.models import Order

    order = Order.objects.filter(order_number=order_number).first()
    if order is None:
        raise ToolError(f'order not found: {order_number}')
    chosen = None
    if lines:
        open_by_sku: dict[str, list] = {}
        for item, remaining in open_lines(order):
            open_by_sku.setdefault((item.sku or '').strip().lower(), []).append((item, remaining))
        chosen = {}
        for line in lines:
            sku = str((line or {}).get('sku') or '').strip().lower()
            matches = open_by_sku.get(sku) or []
            if not sku or not matches:
                raise ToolError(f'no open line with SKU {sku!r} on order #{order_number}')
            if len(matches) > 1:
                raise ToolError(f'SKU {sku!r} names more than one line on this order')
            item = matches[0][0]
            chosen[str(item.pk)] = chosen.get(str(item.pk), 0) + int(line.get('quantity') or 0)
    try:
        fulfillment = create_fulfillment(
            order,
            chosen,
            tracking_number=tracking_number,
            tracking_url=tracking_url,
            carrier=carrier,
            mark_shipped=marks_shipped_default() if mark_shipped is None else bool(mark_shipped),
        )
    except FulfilmentError as exc:
        raise ToolError(str(exc)) from None
    # create_fulfillment moved this instance along (a protected status field
    # cannot be refreshed from the database).
    shipped = [
        {'sku': fi.order_item.sku, 'name': fi.order_item.product_name, 'quantity': fi.quantity}
        for fi in fulfillment.items.select_related('order_item')
    ]
    left = sum(remaining for _item, remaining in open_lines(order))
    return ToolResult(
        output={
            'order_number': order.order_number,
            'status': order.status,
            'parcel': shipped,
            'tracking_number': fulfillment.tracking_number,
            'units_left_to_ship': left,
        },
        display=f'#{order.order_number}: parcel of {sum(s["quantity"] for s in shipped)} units, '
        f'order {order.get_status_display().lower()}',
    )


@tool(
    name='orders.ship_many',
    description=(
        'Ship several orders at once: each leaves whole, in one parcel with every unit '
        'still to send, with its own tracking number if you have one. Only orders that '
        'wait to be shipped are taken (orders.search with waiting=to_ship); the answer '
        'names the others and why. The buyers are emailed, and a held card is charged as '
        "the store's setting says. To send part of an order, use orders.fulfill_lines."
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'orders': {
                'type': 'array',
                'minItems': 1,
                'maxItems': 100,
                'items': {
                    'type': 'object',
                    'properties': {
                        'order_number': {'type': 'string'},
                        'tracking_number': {'type': 'string'},
                        'tracking_url': {'type': 'string'},
                    },
                    'required': ['order_number'],
                },
            },
            'carrier': {'type': 'string', 'description': 'The carrier of all these parcels.'},
        },
        'required': ['orders'],
    },
    requires_approval=True,
)
def orders_ship_many_tool(*, orders: list, carrier: str = '') -> ToolResult:
    from plugins.installed.orders.batch import ship_orders

    parcels = [
        {k: row.get(k) for k in ('order_number', 'tracking_number', 'tracking_url')}
        for row in orders
        if isinstance(row, dict)
    ]
    if not parcels:
        raise ToolError('name at least one order')
    done = ship_orders(parcels, carrier=carrier)
    return ToolResult(
        output={
            'shipped': done.shipped,
            'not_shipped': [{'order_number': n, 'why': why} for n, why in done.refused],
            'still_waiting': done.left,
        },
        display=f'{len(done.shipped)} shipped, {len(done.refused) + len(done.left)} not',
    )


@tool(
    name='orders.edit_lines',
    description=(
        'Change the goods of an order nobody has paid yet and nothing was sent from '
        '(cash on delivery, bank transfer, or a payment link not yet paid): set how '
        'many units a line holds (0 takes it off) and add goods by SKU. A line keeps '
        'the price it was ordered at, the order keeps its discount in proportion to '
        "the goods that stay, and what is added costs today's price. A paid order, "
        'one with a parcel, a download and a gift line cannot be changed here; the '
        'refusal says why.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'order_number': {'type': 'string'},
            'lines': {
                'type': 'array',
                'description': 'New units per line already on the order, e.g. '
                '[{"sku": "MUG-1", "quantity": 1}]; quantity 0 removes the line.',
                'items': {
                    'type': 'object',
                    'properties': {
                        'sku': {'type': 'string'},
                        'quantity': {'type': 'integer', 'minimum': 0},
                    },
                    'required': ['sku', 'quantity'],
                },
            },
            'add': {
                'type': 'array',
                'description': 'Goods to add, by SKU: [{"sku": "CAP-2", "quantity": 1}].',
                'items': {
                    'type': 'object',
                    'properties': {
                        'sku': {'type': 'string'},
                        'quantity': {'type': 'integer', 'minimum': 1},
                    },
                    'required': ['sku', 'quantity'],
                },
            },
            'shipping': {
                'type': 'number',
                'minimum': 0,
                'description': 'A new shipping amount; leave it out to keep the one placed.',
            },
            'note': {'type': 'string', 'description': 'Why, for the timeline and the email.'},
            'notify': {
                'type': 'boolean',
                'description': "Email the customer. Leave it out for the store's setting.",
            },
        },
        'required': ['order_number'],
    },
    requires_approval=True,
)
def orders_edit_lines_tool(  # noqa: PLR0913
    *,
    order_number: str,
    lines: list | None = None,
    add: list | None = None,
    shipping: float | None = None,
    note: str = '',
    notify: bool | None = None,
    agent=None,
    context=None,
) -> ToolResult:
    from plugins.installed.orders.editing import EditError, edit_order, editable_lines
    from plugins.installed.orders.models import Order

    order = Order.objects.filter(order_number=order_number).first()
    if order is None:
        raise ToolError(f'order not found: {order_number}')
    by_sku: dict[str, list] = {}
    for item in editable_lines(order):
        by_sku.setdefault((item.sku or '').strip().lower(), []).append(item)
    quantities: dict[str, int] = {}
    for line in lines or []:
        sku = str((line or {}).get('sku') or '').strip().lower()
        matches = by_sku.get(sku) or []
        if not sku or not matches:
            raise ToolError(f'no line that can be changed has the SKU {sku!r} on #{order_number}')
        if len(matches) > 1:
            raise ToolError(f'SKU {sku!r} names more than one line on this order')
        quantities[str(matches[0].pk)] = (line or {}).get('quantity')
    actor = (context or {}).get('user') if isinstance(context, dict) else None
    try:
        done = edit_order(
            order,
            quantities=quantities,
            add=[
                {'sku': (entry or {}).get('sku', ''), 'quantity': (entry or {}).get('quantity')}
                for entry in add or []
            ],
            shipping=shipping,
            note=note,
            actor=actor,
            notify=notify,
        )
    except EditError as e:
        raise ToolError(str(e)) from e
    return ToolResult(
        output={
            'order_number': order.order_number,
            'changes': done.changes,
            'previous_total': _money_str(done.previous_total),
            'total': _money_str(order.total),
            'customer_emailed': done.notified,
            'lines': [
                {'sku': i.sku, 'name': i.product_name, 'quantity': i.quantity}
                for i in order.items.all()
            ],
        },
        display=(
            f'Order #{order.order_number} updated: {_money_str(done.previous_total)} → '
            f'{_money_str(order.total)}.'
        ),
    )
