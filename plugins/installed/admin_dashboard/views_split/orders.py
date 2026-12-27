"""Auto-split from the legacy admin_dashboard/views.py monolith."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from core.authz import require_capability
from core.plain_errors import explain
from morpheus.app.views import (
    Http404,
    HttpRequest,
    HttpResponse,
    get_object_or_404,
    messages,
    redirect,
    render,
    staff_member_required,
)
from plugins.installed.admin_dashboard.forms import (
    DraftOrderForm,
    FulfillmentForm,
    RefundForm,
)
from plugins.installed.admin_dashboard.views_split._shared import (
    _bulk_ids,
    ajax_or_redirect,
    logger,
    paginate_and_sort,
)

ORDER_STATUS_CHOICES = (
    ('', 'All'),
    ('pending', 'Pending'),
    ('confirmed', 'Confirmed'),
    ('processing', 'Processing'),
    ('partially_fulfilled', 'Partly shipped'),
    ('fulfilled', 'Fulfilled'),
    ('shipped', 'Shipped'),
    ('delivered', 'Delivered'),
    ('cancelled', 'Cancelled'),
    ('refunded', 'Refunded'),
)


#: What Linda uses for the same change (scripts/check_agent_coverage.py).
AGENT_TOOLS = {
    'order_fulfill': 'orders.fulfill_lines',
    'orders_ship': 'orders.ship_many',
    'order_refund': 'orders.refund',
    # Cancel and the status steps are orders.update_status; the rest is
    # orders.mark_paid and orders.set_tracking.
    'order_action': 'orders.update_status',
    'order_new': 'draft_orders.create',
}


def _narrowed(qs, params):
    """The list's filters from its address, for the page and its export alike:
    status, ``awaiting_payment`` and ``todo`` (``orders.todo.FILTERS``, what the home
    page's Today rows link)."""
    from plugins.installed.orders import todo  # noqa: PLC0415

    if params.get('status'):
        qs = qs.filter(status=params['status'])
    if params.get('awaiting_payment') == '1':
        qs = todo.payment_to_confirm(qs)
    if params.get('todo') in todo.FILTERS:
        qs = todo.FILTERS[params['todo']][1](qs)
    return qs


def _searched(qs, search: str):
    """The list's search: an order number, or the buyer's email."""
    from django.db.models import Q  # noqa: PLC0415

    search = (search or '').strip()[:80]
    if not search:
        return qs
    # A whole address is one buyer: "ana@…" is also the end of "dana@…".
    if '@' in search and (one := qs.filter(email__iexact=search)).exists():
        return one
    return qs.filter(Q(order_number__icontains=search) | Q(email__icontains=search))


_SORTS = ('placed_at', 'order_number', 'total', 'status', 'email')
#: What of the list's address an order page keeps, so its arrows walk the same list.
_LIST_PARAMS = ('status', 'todo', 'awaiting_payment', 'q', 'sort', 'dir')


def _default_sort(params) -> str:
    """Newest first, but the queue starts with whoever has waited longest."""
    return 'placed_at' if params.get('todo') == 'to_ship' else '-placed_at'


def _list_query(params) -> str:
    from urllib.parse import urlencode  # noqa: PLC0415

    return urlencode({k: params[k] for k in _LIST_PARAMS if params.get(k)})


def _list_url(request) -> str:
    """The list a bulk or row action was used in, with its filters."""
    from django.urls import reverse  # noqa: PLC0415

    url = reverse('admin_dashboard:orders')
    query = _list_query(request.GET)
    return f'{url}?{query}' if query else url


def _order_url(request, order_number: str) -> str:
    """The order's page, still inside the list it was opened from."""
    from django.urls import reverse  # noqa: PLC0415

    url = reverse('admin_dashboard:order_detail', args=[order_number])
    query = _list_query(request.GET)
    return f'{url}?{query}' if query else url


def _neighbours(params, order) -> dict:
    """The orders before and after this one in the list it was opened from, and its
    place there. Found by the list's own order rather than by position: an order just
    shipped has left the queue, and the one after it is still next."""
    from django.db.models import Q  # noqa: PLC0415

    from plugins.installed.orders.models import Order  # noqa: PLC0415

    default = _default_sort(params)
    field, descending = default.lstrip('-'), default.startswith('-')
    if params.get('sort') in _SORTS:
        field, descending = params['sort'], params.get('dir') == 'desc'
    value = getattr(order, field)
    value = getattr(value, 'amount', value)
    qs = _searched(_narrowed(Order.objects.all(), params), params.get('q', ''))
    # The list breaks a tie by pk upwards, whichever way it is sorted.
    earlier, later = ('gt', 'lt') if descending else ('lt', 'gt')
    up = Q(**{f'{field}__{earlier}': value}) | Q(**{field: value, 'pk__lt': order.pk})
    down = Q(**{f'{field}__{later}': value}) | Q(**{field: value, 'pk__gt': order.pk})
    ahead, behind = ('', '-') if descending else ('-', '')
    before = qs.filter(up)
    out = {
        'previous': before.order_by(f'{ahead}{field}', '-pk')
        .values_list('order_number', flat=True)
        .first(),
        'next': qs.filter(down)
        .order_by(f'{behind}{field}', 'pk')
        .values_list('order_number', flat=True)
        .first(),
    }
    if _list_query(params) and qs.filter(pk=order.pk).exists():
        out['place'] = before.count() + 1
        out['total'] = qs.count()
    return out


@staff_member_required
@require_capability('orders.read')
def orders_list(request: HttpRequest) -> HttpResponse:
    status_filter = request.GET.get('status', '')
    awaiting_payment = request.GET.get('awaiting_payment') == '1'
    awaiting_payment_count = 0
    todo_label = ''
    search = request.GET.get('q', '').strip()[:80]
    queue = request.GET.get('todo') == 'to_ship'
    to_ship_count = 0
    orders: list[Any] = []
    status_counts: dict[str, int] = {}
    paging_ctx: dict[str, Any] = {}
    try:
        from django.db.models import Count

        from plugins.installed.orders import todo
        from plugins.installed.orders.models import Order

        todo_label = todo.FILTERS.get(request.GET.get('todo', ''), ('',))[0]
        unfiltered = _searched(Order.objects.all(), search)
        status_counts = {
            row['status']: row['c'] for row in unfiltered.values('status').annotate(c=Count('id'))
        }
        qs = _narrowed(Order.objects.select_related('customer', 'channel'), request.GET)
        awaiting_payment_count = todo.payment_to_confirm(Order.objects.all()).count()
        to_ship_count = todo.to_ship(unfiltered).count()
        qs = _searched(qs, search)
        page_obj, paging_ctx = paginate_and_sort(
            request,
            qs,
            default_sort=_default_sort(request.GET),
            allowed_sorts=_SORTS,
            tiebreak='pk',
        )
        orders = _with_shipping(page_obj.object_list)
        load_error = False
    except Exception:  # noqa: BLE001
        # Honest failure state — never render "No orders yet" over a DB error.
        logger.exception('orders_list: query failed')
        orders = []
        load_error = True
    # Drafts surface inside the Orders page rather than as a separate
    # sidebar entry — staff sees drafts and real orders side by side.
    draft_count = 0
    drafts_url = ''
    from plugins.registry import app_registry

    # draft_orders is optional: only query it while enabled, so disabling it
    # removes the Drafts button here (a disabled plugin is still importable).
    if app_registry.is_active('draft_orders'):
        try:
            from plugins.installed.draft_orders.models import DraftOrder

            draft_count = DraftOrder.objects.exclude(status='converted').count()
            drafts_url = '/dashboard/draft-orders/'
        except Exception:  # noqa: BLE001, S110
            pass

    return render(
        request,
        'admin_dashboard/orders.html',
        {
            'orders': orders,
            'load_error': load_error,
            'status_filter': status_filter,
            'awaiting_payment': awaiting_payment,
            'awaiting_payment_count': awaiting_payment_count,
            'todo_label': '' if queue else todo_label,
            'queue': queue,
            'queue_tab': {
                'param': 'todo',
                'value': 'to_ship',
                'label': 'To ship',
                'count': to_ship_count,
            },
            'list_query': _list_query(request.GET),
            # A state no order is in is no tab (they wrapped to a second row).
            'status_choices': [
                (value, label)
                for value, label in ORDER_STATUS_CHOICES
                if not value or status_counts.get(value) or value == request.GET.get('status')
            ],
            'status_counts': status_counts,
            'search': search,
            'draft_count': draft_count,
            'drafts_url': drafts_url,
            **_list_head(request, paging_ctx.get('page_obj'), drafts_url, draft_count),
            'active_nav': 'orders',
            'breadcrumb_trail': [
                {'label': 'Dashboard', 'url': '/dashboard/'},
                {'label': 'Orders'},
            ],
            **paging_ctx,
        },
    )


def _with_shipping(orders) -> list:
    """The page's orders, each with the units it still has to send (``to_send``) and
    whether it waits to be shipped (``ready_to_ship``), which gives its row a Ship
    button."""
    from plugins.installed.orders.batch import waiting  # noqa: PLC0415

    out = []
    for row in waiting(orders):
        row['order'].to_send = row['units']
        row['order'].ready_to_ship = row['ready']
        out.append(row['order'])
    return out


def _list_head(request, page_obj, drafts_url: str, draft_count: int) -> dict:
    """The list's head (_page_head.html): Create order is the one main action;
    Drafts (while that app is on) and Export go under More."""
    from django.urls import reverse

    more = []
    if drafts_url:
        more.append(
            {'label': 'Drafts', 'url': drafts_url, 'icon': 'file-text', 'badge': draft_count or ''}
        )
    export = reverse('admin_dashboard:orders_export')
    if request.GET:
        export = f'{export}?{request.GET.urlencode()}'
    more.append({'label': 'Export', 'url': export, 'icon': 'download'})
    count = page_obj.paginator.count if page_obj else None
    return {
        'head_subtitle': '' if count is None else f'{count:,} order{"" if count == 1 else "s"}',
        'head_primary': {
            'label': 'Create order',
            'url': reverse('admin_dashboard:order_new'),
            'modal': 'follow',
        },
        'head_more': more,
    }


def _delivered_without_parcel(item) -> bool:
    """Whether an app delivers this order line itself (digital_products answers
    ORDER_LINE_DELIVERY for its downloads). A switched-off app answers nothing, so
    its lines fall back to the fulfilment form instead of a promise nobody keeps."""
    from morpheus.core import MorpheusEvents, hook_registry

    try:
        answer = hook_registry.filter(MorpheusEvents.ORDER_LINE_DELIVERY, None, order_item=item)
    except Exception:  # noqa: BLE001 — a broken answer keeps the fulfilment form
        return False
    return answer is not None


@staff_member_required
@require_capability('orders.read')
def order_detail(request: HttpRequest, order_number: str) -> HttpResponse:
    order = None
    try:
        from plugins.installed.orders.models import Order

        order = (
            Order.objects.select_related('customer', 'channel')
            .prefetch_related('items', 'items__product', 'items__variant', 'events', 'fulfillments')
            .get(order_number=order_number)
        )
    except Exception:  # noqa: BLE001
        order = None
    refunds: list[Any] = []
    refunded_total = None
    fulfillments: list[Any] = []
    if order is not None:
        try:
            refunds = list(order.refunds.all().order_by('-created_at'))
            if refunds:
                refunded_total = sum((r.amount for r in refunds[1:]), refunds[0].amount)
        except Exception:  # noqa: BLE001, S110
            pass
        try:  # noqa: SIM105
            fulfillments = list(
                order.fulfillments.all()
                .prefetch_related('items', 'items__order_item')
                .order_by('-created_at')
            )
        except Exception:  # noqa: BLE001, S110
            pass
    # Panels other apps contribute (ORDER_DETAIL_PANELS); a disabled app adds none.
    detail_panels: list[dict[str, Any]] = []
    if order is not None:
        try:
            from morpheus.core import MorpheusEvents, hook_registry

            panels = hook_registry.filter(
                MorpheusEvents.ORDER_DETAIL_PANELS, [], order=order, request=request
            )
            detail_panels = sorted(
                (p for p in panels if isinstance(p, dict)), key=lambda p: p.get('priority', 50)
            )
        except Exception:  # noqa: BLE001 — never break the order page over a panel
            detail_panels = []
    # An order of downloads only has nothing to fulfil or track: its lines reach
    # the buyer by themselves (the digital_products app answers for them), so the
    # page offers no fulfilment. Until v0.148.0 the owner delivered a PDF by
    # "shipping" it.
    lines = list(order.items.all()) if order is not None else []
    nothing_to_ship = bool(lines) and all(_delivered_without_parcel(it) for it in lines)
    cancel_preview = None
    around: dict[str, Any] = {}
    head: dict[str, Any] = {}
    if order is not None:
        around = _neighbours(request.GET, order)
        head = _order_head(request, order, nothing_to_ship)
        from plugins.installed.orders.cancellation import preview as cancel_preview_for

        cancel_preview = cancel_preview_for(order)
    return render(
        request,
        'admin_dashboard/order_detail.html',
        {
            'order': order,
            'cancel_preview': cancel_preview,
            'nothing_to_ship': nothing_to_ship,
            'order_detail_panels': detail_panels,
            'refunds': refunds,
            'refunded_total': refunded_total,
            'status_steps': _status_steps(order),
            'fulfillments': fulfillments,
            'around': around,
            'list_query': _list_query(request.GET),
            'todo_label': _todo_label(request.GET),
            **head,
            'active_nav': 'orders',
            'breadcrumb_trail': [
                {'label': 'Dashboard', 'url': '/dashboard/'},
                {'label': 'Orders', 'url': '/dashboard/orders/'},
                {'label': f'#{order.order_number}' if order else order_number},
            ],
        },
    )


def _todo_label(params) -> str:
    from plugins.installed.orders import todo  # noqa: PLC0415

    return todo.FILTERS.get(params.get('todo', ''), ('',))[0]


def _status_steps(order) -> list[dict]:
    """The stages an order walks through, with the one it is at. A cancelled or
    refunded order is off this rail: its pill says so. Shipped had no step until
    v0.247.0, so a sent order's rail showed no progress at all."""
    from plugins.installed.orders.fulfilment import marks_shipped_default  # noqa: PLC0415

    status = getattr(order, 'status', '')
    steps = [('pending', 'Pending'), ('confirmed', 'Confirmed'), ('processing', 'Processing')]
    if status == 'partially_fulfilled':
        steps.append(('partially_fulfilled', 'Partly shipped'))
    if status == 'fulfilled' or not marks_shipped_default():
        # Only a store that marks orders fulfilled first has this stage.
        steps.append(('fulfilled', 'Fulfilled'))
    steps += [('shipped', 'Shipped'), ('delivered', 'Delivered')]
    at = next((i for i, (key, _label) in enumerate(steps) if key == status), -1)
    return [
        {'key': key, 'label': label, 'done': i < at, 'current': i == at}
        for i, (key, label) in enumerate(steps)
    ]


def _customer_name(order) -> str:
    """The buyer's name: the account's, else the one on the address."""
    address = order.shipping_address or order.billing_address or {}
    return (
        (order.customer.get_full_name() if order.customer else '')
        or f'{address.get("first_name") or ""} {address.get("last_name") or ""}'
    ).strip()


def _order_head(request, order, nothing_to_ship: bool) -> dict:
    """The order page's one main button and the state steps under More. An order that
    waits to be shipped goes straight to its parcel: recording one confirms and
    processes the order on the way, which used to be two clicks of their own."""
    from django.urls import reverse  # noqa: PLC0415

    from core.authz import viewer  # noqa: PLC0415
    from plugins.installed.orders import todo  # noqa: PLC0415
    from plugins.installed.orders.fulfilment import open_lines  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    this = Order.objects.filter(pk=order.pk)
    status = order.status
    can_ship = bool(open_lines(order)) and not nothing_to_ship
    main = ''
    if can_ship and todo.to_ship(this).exists():
        main = 'ship'
    elif status == 'shipped':
        main = 'deliver'
    elif todo.payment_to_confirm(this).exists():
        main = 'mark_paid'
    elif status == 'fulfilled':
        main = 'mark_shipped'
    steps = []
    if status == 'pending':
        steps.append({'action': 'confirm', 'label': 'Confirm order', 'icon': 'check'})
    elif status == 'confirmed':
        steps.append({'action': 'process', 'label': 'Start processing', 'icon': 'cog'})
    same_buyer = 0
    if order.email:
        same_buyer = Order.objects.filter(email__iexact=order.email).count()
    query = _list_query(request.GET)
    links = {
        key: reverse(f'admin_dashboard:{name}', args=[order.order_number])
        + (f'?{query}' if query else '')
        for key, name in (
            ('order_action_url', 'order_action'),
            ('ship_url', 'order_fulfill'),
            ('refund_url', 'order_refund'),
        )
    }
    return {
        **links,
        'customer_name': _customer_name(order),
        'main_action': main,
        'step_actions': steps,
        # An order nobody paid yet can still be sent, from More.
        'can_ship': can_ship and status not in ('cancelled', 'refunded', 'shipped', 'delivered'),
        'same_buyer': same_buyer,
        'may_open_customer': viewer(request.user)('crm.read'),
    }


# ── Products ──────────────────────────────────────────────────────────────────


@staff_member_required
@require_capability('orders.write')
def order_new(request: HttpRequest) -> HttpResponse:
    """Create a draft order from the dashboard.

    Real `orders.Order` rows are produced by the storefront checkout or by
    converting a draft — staff don't hand-craft FSM-managed orders.
    """
    from plugins.registry import app_registry

    # The page only produces draft_orders rows: with that optional plugin
    # disabled there is nothing to create here — 404 (ADR 0013).
    if not app_registry.is_active('draft_orders'):
        raise Http404('The Draft orders app is disabled.')
    customers: list[Any] = []
    try:
        from django.contrib.auth import get_user_model

        User = get_user_model()
        customers = list(User.objects.order_by('-date_joined')[:200])
    except Exception:  # noqa: BLE001, S110
        pass

    if request.method == 'POST':
        form = DraftOrderForm(request.POST)
        if form.is_valid():
            draft = form.save()
            messages.success(request, f'Draft order #{draft.number} created.')
            return redirect(f'/dashboard/draft-orders/{draft.number}/')
    else:
        form = DraftOrderForm()
    return render(
        request,
        'admin_dashboard/order_new.html',
        {
            'form': form,
            'customers': customers,
            'active_nav': 'orders',
        },
    )


def _mark_order_paid(order, **kwargs) -> bool:
    from plugins.installed.orders.services import mark_paid_by_hand

    return mark_paid_by_hand(order, **kwargs)


def _mark_paid_action(request: HttpRequest, order) -> None:
    """The order page's "Mark as paid": refused for a held card payment."""
    if order.payment_status == 'authorized':
        messages.error(
            request,
            'This card payment is held, not charged: use "Charge now" on the Payment panel.',
        )
        return
    if not _mark_order_paid(order):
        messages.error(request, f'Order #{order.order_number} cannot be marked paid now.')
        return
    messages.success(request, f'Order #{order.order_number} marked paid.')


def _cancel_action(request: HttpRequest, order) -> None:
    """The order page's Cancel, through orders' one cancel rule: a shipped
    order is refused, and staff_cancel_refund decides the money."""
    from plugins.installed.orders.cancellation import CancelRefused, cancel_with_refund

    try:
        result = cancel_with_refund(
            order,
            reason=request.POST.get('reason', '') or 'Cancelled from dashboard',
            actor=request.user,
        )
    except CancelRefused as e:
        messages.error(request, str(e))
        return
    messages.success(request, f'Order #{order.order_number} cancelled. {result.note}'.strip())


@staff_member_required
@require_capability('orders.write')
def order_action(request: HttpRequest, order_number: str) -> HttpResponse:
    """POST-only side-effects on an existing order (cancel, mark paid, …)."""
    if request.method != 'POST':
        return redirect(_order_url(request, order_number))

    from plugins.installed.orders.models import Order

    order = get_object_or_404(Order, order_number=order_number)
    action = request.POST.get('action', '')

    try:
        if action == 'cancel':
            _cancel_action(request, order)
        elif action == 'confirm':
            order.confirm()
            order.save()
            messages.success(request, f'Order #{order.order_number} confirmed.')
        elif action == 'process':
            order.process()
            order.save()
            messages.success(request, f'Order #{order.order_number} marked as processing.')
        elif action == 'fulfill':
            order.fulfill()
            order.save()
            messages.success(request, f'Order #{order.order_number} marked as fulfilled.')
        elif action == 'ship':
            tracking = (request.POST.get('tracking_number') or '').strip()[:200]
            order.ship(tracking_number=tracking)
            order.save()
            messages.success(request, f'Order #{order.order_number} marked as shipped.')
        elif action == 'deliver':
            order.deliver()
            order.save()
            messages.success(request, f'Order #{order.order_number} marked as delivered.')
        elif action == 'mark_paid':
            _mark_paid_action(request, order)
        elif action == 'add_tracking':
            tracking = (request.POST.get('tracking_number') or '').strip()[:200]
            method = (request.POST.get('shipping_method') or '').strip()[:100]
            order.tracking_number = tracking
            if method:
                order.shipping_method = method
            order.save(update_fields=['tracking_number', 'shipping_method', 'updated_at'])
            order.log_event('TRACKING_UPDATED', message=tracking)
            messages.success(request, 'Tracking updated.')
        else:
            messages.error(request, 'Nothing was changed: reload the page and try again.')
    except Exception as e:  # noqa: BLE001 — FSM rejects illegal transitions
        messages.error(request, explain(e, f'Order #{order.order_number} was not changed'))

    return ajax_or_redirect(request, _order_url(request, order_number))


@staff_member_required
@require_capability('orders.write')
def order_fulfill(request: HttpRequest, order_number: str) -> HttpResponse:
    """Record one parcel of an order: the units in it and its tracking
    (orders.fulfilment). The parcel that completes the order ships it."""
    from plugins.installed.orders.batch import partly_refunded
    from plugins.installed.orders.fulfilment import FulfilmentError
    from plugins.installed.orders.models import Order

    order = get_object_or_404(Order, order_number=order_number)
    if request.method == 'POST':
        form = FulfillmentForm(request.POST, order=order)
        if form.is_valid():
            try:
                form.save()
            except FulfilmentError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, f'Parcel recorded for order #{order.order_number}.')
                return redirect(_order_url(request, order.order_number))
    else:
        form = FulfillmentForm(order=order)
    return render(
        request,
        'admin_dashboard/order_fulfill.html',
        {
            'form': form,
            'order': order,
            'order_url': _order_url(request, order.order_number),
            'refunded': bool(partly_refunded([order.pk])),
            'active_nav': 'orders',
        },
    )


@staff_member_required
@require_capability('orders.refund')
def order_refund(request: HttpRequest, order_number: str) -> HttpResponse:
    from plugins.installed.orders.models import Order

    order = get_object_or_404(Order, order_number=order_number)
    if request.method == 'POST':
        form = RefundForm(request.POST, order=order)
        if form.is_valid():
            try:
                refund = form.save(actor=request.user)
            except ValueError as exc:  # over the refundable balance (a race past the form)
                messages.error(request, str(exc))
            else:
                if refund.repeated:
                    messages.warning(
                        request,
                        f'A refund of {refund.amount} was made a moment ago, so this one was '
                        'not sent again. For a second refund of the same amount, add a note.',
                    )
                else:
                    messages.success(request, f'Refund of {refund.amount} recorded.')
                return redirect(_order_url(request, order.order_number))
    else:
        form = RefundForm(order=order)
    return render(
        request,
        'admin_dashboard/order_refund.html',
        {
            'form': form,
            'order': order,
            'order_url': _order_url(request, order.order_number),
            'active_nav': 'orders',
        },
    )


# ── Product variants ──────────────────────────────────────────────────────────


@staff_member_required
@require_capability('orders.write')
def order_notes(request: HttpRequest, order_number: str) -> HttpResponse:
    """Save the staff-only notes on an order (never shown to the customer)."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    order = get_object_or_404(Order, order_number=order_number)
    if request.method == 'POST':
        order.staff_notes = (request.POST.get('staff_notes') or '').strip()[:5000]
        order.save(update_fields=['staff_notes', 'updated_at'])
        order.log_event('NOTES_UPDATED')
        messages.success(request, 'Notes saved.')
    return redirect(_order_url(request, order_number))


def _seller() -> dict:
    """Who an order's printed documents come from: the store, with the business
    details set on the orders app's settings (read fresh: another worker may
    have saved them)."""
    from core.models import StoreSettings  # noqa: PLC0415
    from plugins.registry import app_registry  # noqa: PLC0415

    store = StoreSettings.objects.first() or StoreSettings()
    config: dict = {}
    plugin = app_registry.get('orders')
    if plugin is not None:
        plugin.invalidate_config_cache()
        config = plugin.get_config()
    return {
        'name': (config.get('invoice_business_name') or '').strip() or store.store_name,
        'address': (config.get('invoice_address') or '').strip(),
        'tax_id': (config.get('invoice_tax_id') or '').strip(),
        'email': store.contact_email,
        'phone': store.support_phone,
        # An empty FileField is falsy but raises on .url.
        'logo': store.logo.url if store.logo else '',
    }


@staff_member_required
@require_capability('orders.read')
def order_invoice(request: HttpRequest, order_number: str) -> HttpResponse:
    """A print-ready invoice for one order (the browser prints or saves it as PDF)."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    order = get_object_or_404(Order.objects.prefetch_related('items'), order_number=order_number)
    labels = {
        'cod': 'Cash on delivery',
        'manual': 'Bank transfer',
        'stripe': 'Card',
        'paypal': 'PayPal',
    }
    return render(
        request,
        'admin_dashboard/order_invoice.html',
        {
            'order': order,
            'seller': _seller(),
            'payment_method': labels.get(order.payment_gateway, order.payment_gateway or '—'),
        },
    )


def _item_ships(item) -> bool:
    """Whether an order line is packed: the storefront's rule (the variant
    overrides the product); a line whose product is gone is packed."""
    target = item.variant if item.variant is not None else item.product
    return bool(getattr(target, 'requires_shipping', True))


@staff_member_required
@require_capability('orders.read')
def order_packing_slip(request: HttpRequest, order_number: str) -> HttpResponse:
    """A print-ready packing slip: what goes in the box and where it goes, no prices.

    ``?fulfillment=<id>`` lists one shipment; otherwise the items still to send,
    or the whole order once everything has been sent (a reprint).
    """
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    order = get_object_or_404(
        Order.objects.prefetch_related('items__product', 'items__variant'),
        order_number=order_number,
    )
    return render(
        request,
        'admin_dashboard/order_packing_slip.html',
        {'seller': _seller(), 'slips': [_slip(order, request.GET.get('fulfillment', ''))]},
    )


def _slip(order, wanted: str = '') -> dict:
    """What one packing slip lists (order_packing_slip's rule)."""
    items = list(order.items.all())
    shipment = None
    if wanted:
        # Compared as text: a malformed id is a 404, never a 500.
        shipment = next(
            (f for f in order.fulfillments.prefetch_related('items') if str(f.pk) == wanted),
            None,
        )
        if shipment is None:
            raise Http404('No such shipment on this order.')
        quantities = {fi.order_item_id: fi.quantity for fi in shipment.items.all()}
        covers = 'shipment'
    else:
        quantities = {i.pk: i.quantity - i.fulfilled_quantity for i in items}
        covers = 'open'
        if not any(q > 0 for q in quantities.values()):
            quantities = {i.pk: i.quantity for i in items}
            covers = 'all'
    lines = []
    not_packed = 0
    for item in items:
        quantity = quantities.get(item.pk, 0)
        if quantity <= 0:
            continue
        if not _item_ships(item):
            not_packed += 1
            continue
        lines.append({'item': item, 'quantity': quantity})
    return {
        'order': order,
        'shipment': shipment,
        'covers': covers,
        'lines': lines,
        'not_packed': not_packed,
    }


@staff_member_required
@require_capability('orders.read')
def orders_packing_slips(request: HttpRequest) -> HttpResponse:
    """The packing slips of several orders as one print, a page each:
    ``?orders=<number>,<number>``, in that order."""
    from plugins.installed.orders.batch import MAX_ORDERS  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    numbers = [n.strip() for n in request.GET.get('orders', '').split(',') if n.strip()]
    numbers = list(dict.fromkeys(numbers))[:MAX_ORDERS]
    found = {
        o.order_number: o
        for o in Order.objects.filter(order_number__in=numbers).prefetch_related(
            'items__product', 'items__variant'
        )
    }
    slips = [_slip(found[n]) for n in numbers if n in found]
    if not slips:
        messages.warning(request, 'No orders to print a packing slip for.')
        return redirect('admin_dashboard:orders')
    return render(
        request,
        'admin_dashboard/order_packing_slip.html',
        {'seller': _seller(), 'slips': slips},
    )


_EXPORT_HEADER = [
    'Order', 'Placed', 'Status', 'Payment', 'Payment method', 'Email', 'Name', 'Country',
    'Items', 'Subtotal', 'Discount', 'Shipping', 'Tax', 'Extras', 'Total', 'Currency',
    'Tracking',
]  # fmt: skip


def _csv_cell(value) -> str:
    """One CSV cell. A leading = + - @ makes a spreadsheet run the cell as a
    formula, and names and addresses here are typed by shoppers."""
    text = '' if value is None else str(value)
    return f"'{text}" if text.startswith(('=', '+', '-', '@', '\t', '\r')) else text


def _order_export_row(order) -> list:
    addr = order.shipping_address if isinstance(order.shipping_address, dict) else {}
    name = ' '.join(p for p in (addr.get('first_name'), addr.get('last_name')) if p)
    extras = sum((e['amount'].amount for e in order.extra_lines), Decimal('0'))

    def amount(money) -> str:
        return f'{money.amount:.2f}' if money is not None else ''

    return [
        order.order_number,
        order.placed_at.strftime('%Y-%m-%d %H:%M') if order.placed_at else '',
        order.get_status_display(),
        order.payment_status,
        order.payment_gateway,
        order.email,
        name,
        addr.get('country', ''),
        sum(item.quantity for item in order.items.all()),
        amount(order.subtotal),
        amount(order.discount_total),
        amount(order.shipping_total),
        amount(order.total_tax),
        f'{extras:.2f}',
        amount(order.total),
        str(order.total.currency) if order.total is not None else '',
        order.tracking_number,
    ]


def _orders_csv(queryset, filename: str = 'orders'):
    """Stream ``queryset`` as a CSV download, newest first."""
    import csv  # noqa: PLC0415

    from django.http import StreamingHttpResponse  # noqa: PLC0415
    from django.utils import timezone  # noqa: PLC0415

    class _Echo:
        def write(self, value):
            return value

    writer = csv.writer(_Echo())

    def rows():
        yield writer.writerow(_EXPORT_HEADER)
        for order in (
            queryset.prefetch_related('items').order_by('-placed_at').iterator(chunk_size=500)
        ):
            yield writer.writerow([_csv_cell(v) for v in _order_export_row(order)])

    response = StreamingHttpResponse(rows(), content_type='text/csv; charset=utf-8')
    stamp = timezone.now().strftime('%Y%m%d')
    response['Content-Disposition'] = f'attachment; filename="{filename}-{stamp}.csv"'
    return response


@staff_member_required
@require_capability('orders.read')
def orders_export(request: HttpRequest) -> HttpResponse:
    """CSV of the orders the list is showing: the same filters and search.
    (Export used to hand over the product catalogue.)"""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    return _orders_csv(_searched(_narrowed(Order.objects.all(), request.GET), request.GET.get('q')))


def _bulk_cancel(request: HttpRequest, qs) -> None:
    """Cancel each selected order through orders' one cancel rule, and name the
    orders paid back, those whose refund waits or failed, and those left alone
    (shipped, a parcel on its way, or closed)."""
    from plugins.installed.orders.cancellation import CancelRefused, cancel_with_refund

    cancelled = 0
    by_state: dict[str, list[str]] = {'paid_back': [], 'waiting': [], 'failed': []}
    refused: list[str] = []
    for o in qs:
        try:
            result = cancel_with_refund(o, reason='Bulk cancel from dashboard', actor=request.user)
        except CancelRefused:
            refused.append(o.order_number)
            continue
        except Exception:  # noqa: BLE001 — one bad order must not abort the batch
            logger.warning('bulk cancel of %s failed', o.order_number, exc_info=True)
            refused.append(o.order_number)
            continue
        cancelled += 1
        if result.refund_state in by_state:
            by_state[result.refund_state].append(o.order_number)
    parts = [f'Cancelled {cancelled} order(s).']
    if by_state['paid_back']:
        parts.append(f'Paid back: {_order_list(by_state["paid_back"])}.')
    if by_state['waiting']:
        parts.append(
            f'Refund recorded, not paid back yet (settle it on the order page): '
            f'{_order_list(by_state["waiting"])}.'
        )
    if by_state['failed']:
        parts.append(
            f'Refund failed (refund it from Issue refund): {_order_list(by_state["failed"])}.'
        )
    if refused:
        parts.append(
            f'Not cancelled (shipped, a parcel on its way, or closed): {_order_list(refused)}.'
        )
    ok = cancelled and not refused and not by_state['failed']
    (messages.success if ok else messages.warning)(request, ' '.join(parts))


def _order_list(numbers: list[str], shown: int = 10) -> str:
    """'#1001, #1002 and 3 more' for a bulk action's message."""
    text = ', '.join(f'#{n}' for n in numbers[:shown])
    if len(numbers) > shown:
        text += f' and {len(numbers) - shown} more'
    return text


@staff_member_required
@require_capability('orders.write')
def orders_bulk(request: HttpRequest) -> HttpResponse:
    """Bulk action endpoint for the orders list page.

    Supported actions: ``mark_paid`` (flip payment_status to paid),
    ``cancel`` (transition to cancelled, fires the cancel hook),
    ``export`` (CSV of the selected orders), ``packing_slips`` (one print).
    """
    if request.method != 'POST':
        return redirect(_list_url(request))
    from plugins.installed.orders.models import Order

    action = (request.POST.get('action') or '').strip()
    ids = _bulk_ids(request)
    if not ids:
        messages.warning(request, 'No orders selected.')
        return redirect(_list_url(request))

    qs = Order.objects.filter(pk__in=ids)
    count = qs.count()
    if count == 0:
        messages.warning(request, 'No matching orders found.')
        return redirect(_list_url(request))

    if action == 'mark_paid':
        # Per-order (not qs.update) so ORDER_PAID fires for each — a bulk
        # payment_status update skipped all fulfillment side-effects.
        paid = 0
        for o in qs:
            try:
                if _mark_order_paid(o):
                    paid += 1
            except Exception:  # noqa: BLE001, S112 — one bad order must not abort the batch
                continue
        messages.success(request, f'Marked {paid} order(s) as paid.')
    elif action == 'cancel':
        _bulk_cancel(request, qs)
    elif action == 'export':
        return _orders_csv(qs, filename='orders-selected')
    elif action == 'packing_slips':
        from urllib.parse import urlencode

        from django.urls import reverse

        # Oldest first, the order the queue is packed in; by number, since a page of
        # ids makes an address longer than the server reads.
        numbers = qs.order_by('placed_at', 'pk').values_list('order_number', flat=True)
        query = urlencode({'orders': ','.join(numbers)}, safe=',')
        return redirect(f'{reverse("admin_dashboard:orders_packing_slips")}?{query}')
    else:
        messages.warning(request, 'Choose what to do with the selected orders.')
    return redirect(_list_url(request))


@staff_member_required
@require_capability('orders.write')
def orders_ship(request: HttpRequest) -> HttpResponse:
    """Ship the orders ticked in the list. The first POST (the list's Ship button) shows
    what goes out, with a tracking number field each; the page's own POST carries
    ``apply`` and records the parcels."""
    from plugins.installed.orders.batch import (
        MAX_ORDERS,
        ship_orders,
        waiting,
        why_not,
    )
    from plugins.installed.orders.fulfilment import line_edits
    from plugins.installed.orders.models import Order

    if request.method != 'POST':
        return redirect('/dashboard/orders/?todo=to_ship')
    if request.POST.get('apply'):
        parcels = [
            {
                'order_number': number,
                'tracking_number': request.POST.get(f'tracking_{number}', ''),
                'units': _whole(request.POST.get(f'units_{number}')),
                'edits': _whole(request.POST.get(f'edits_{number}')),
            }
            for number in request.POST.getlist('orders')[:MAX_ORDERS]
        ]
        _report_shipped(
            request, ship_orders(parcels, carrier=(request.POST.get('carrier') or '').strip())
        )
        return redirect('/dashboard/orders/?todo=to_ship')

    ids = [raw for raw in _bulk_ids(request) if _is_uuid(raw)][:MAX_ORDERS]
    rows = waiting(Order.objects.filter(pk__in=ids).order_by('placed_at', 'pk'))
    if not rows:
        messages.warning(request, 'No orders selected.')
        return redirect('/dashboard/orders/?todo=to_ship')
    ready = [r for r in rows if r['ready'] and r['units'] and not r['refunded']]
    for row in ready:
        row['edits'] = line_edits(row['order'].metadata)
    return render(
        request,
        'admin_dashboard/orders_ship.html',
        {
            'rows': ready,
            'left_out': [
                {'order': r['order'], 'why': why_not(r['order'])} for r in rows if r not in ready
            ],
            'numbers': ','.join(r['order'].order_number for r in ready),
            'active_nav': 'orders',
            'breadcrumb_trail': [
                {'label': 'Orders', 'url': '/dashboard/orders/'},
                {'label': 'Ship orders'},
            ],
        },
    )


def _is_uuid(raw: str) -> bool:
    import uuid  # noqa: PLC0415

    try:
        uuid.UUID(raw)
    except ValueError:
        return False
    return True


def _whole(raw) -> int | None:
    return int(raw) if (raw or '').isdigit() else None


def _report_shipped(request: HttpRequest, done) -> None:
    """Say what a batch did: how many left, which did not and why."""
    if done.shipped:
        n = len(done.shipped)
        messages.success(request, f'Shipped {n} order{"" if n == 1 else "s"}.')
    if done.refused:
        why = '; '.join(f'#{number}: {reason}' for number, reason in done.refused[:10])
        more = f' and {len(done.refused) - 10} more' if len(done.refused) > 10 else ''
        messages.warning(request, f'Not shipped: {why}{more}.')
    if done.left:
        messages.warning(
            request,
            f'There was no time for {_order_list(done.left)}. They still wait here: '
            'ship them in another go.',
        )
    if not (done.shipped or done.refused or done.left):
        messages.warning(request, 'No orders selected.')
