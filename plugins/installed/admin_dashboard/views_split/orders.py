"""Auto-split from the legacy admin_dashboard/views.py monolith."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from core.authz import require_capability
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
    ('fulfilled', 'Fulfilled'),
    ('shipped', 'Shipped'),
    ('delivered', 'Delivered'),
    ('cancelled', 'Cancelled'),
    ('refunded', 'Refunded'),
)


#: What Linda uses for the same change (scripts/check_agent_coverage.py).
AGENT_TOOLS = {
    'order_fulfill': 'orders.fulfill_lines',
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


@staff_member_required
@require_capability('orders.read')
def orders_list(request: HttpRequest) -> HttpResponse:
    status_filter = request.GET.get('status', '')
    awaiting_payment = request.GET.get('awaiting_payment') == '1'
    awaiting_payment_count = 0
    todo_label = ''
    search = request.GET.get('q', '').strip()[:80]
    orders: list[Any] = []
    status_counts: dict[str, int] = {}
    paging_ctx: dict[str, Any] = {}
    try:
        from django.db.models import Count

        from plugins.installed.orders import todo
        from plugins.installed.orders.models import Order

        todo_label = todo.FILTERS.get(request.GET.get('todo', ''), ('',))[0]
        unfiltered = Order.objects.all()
        if search:
            unfiltered = unfiltered.filter(order_number__icontains=search) | unfiltered.filter(
                email__icontains=search
            )
        status_counts = {
            row['status']: row['c'] for row in unfiltered.values('status').annotate(c=Count('id'))
        }
        qs = _narrowed(Order.objects.select_related('customer', 'channel'), request.GET)
        awaiting_payment_count = todo.payment_to_confirm(Order.objects.all()).count()
        if search:
            qs = qs.filter(order_number__icontains=search) | qs.filter(email__icontains=search)
        page_obj, paging_ctx = paginate_and_sort(
            request,
            qs,
            default_sort='-placed_at',
            allowed_sorts=('placed_at', 'order_number', 'total', 'status', 'email'),
        )
        orders = list(page_obj.object_list)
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
            'todo_label': todo_label,
            'status_choices': ORDER_STATUS_CHOICES,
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
    refunded_total = Decimal('0')
    fulfillments: list[Any] = []
    if order is not None:
        try:
            refunds = list(order.refunds.all().order_by('-created_at'))
            refunded_total = sum(
                (Decimal(str(r.amount.amount)) for r in refunds),
                Decimal('0'),
            )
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
    # Status stepper — happy-path stages a healthy order walks through.
    # `cancelled` / `refunded` aren't on this rail; they get a separate
    # red pill in the header.
    happy_path = ['pending', 'confirmed', 'processing', 'fulfilled', 'delivered']
    labels = {
        'pending': 'Pending',
        'confirmed': 'Confirmed',
        'processing': 'Processing',
        'fulfilled': 'Fulfilled',
        'delivered': 'Delivered',
    }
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
    cur_status = getattr(order, 'status', '') if order else ''
    cur_idx = happy_path.index(cur_status) if cur_status in happy_path else -1
    # An order of downloads only has nothing to fulfil or track: its lines reach
    # the buyer by themselves (the digital_products app answers for them), so the
    # page offers no fulfilment. Until v0.148.0 the owner delivered a PDF by
    # "shipping" it.
    lines = list(order.items.all()) if order is not None else []
    nothing_to_ship = bool(lines) and all(_delivered_without_parcel(it) for it in lines)
    status_steps = [
        {
            'key': k,
            'label': labels[k],
            'done': cur_idx > i,
            'current': cur_idx == i,
        }
        for i, k in enumerate(happy_path)
    ]
    cancel_preview = None
    if order is not None:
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
            'status_steps': status_steps,
            'fulfillments': fulfillments,
            'active_nav': 'orders',
            'breadcrumb_trail': [
                {'label': 'Dashboard', 'url': '/dashboard/'},
                {'label': 'Orders', 'url': '/dashboard/orders/'},
                {'label': f'#{order.order_number}' if order else order_number},
            ],
        },
    )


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
        return redirect('admin_dashboard:order_detail', order_number=order_number)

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
            messages.error(request, f'Unknown action "{action}".')
    except Exception as e:  # noqa: BLE001 — FSM rejects illegal transitions
        logger.warning('order_action %s on %s failed: %s', action, order_number, e)
        messages.error(request, f'Action failed: {e}')

    return ajax_or_redirect(request, 'admin_dashboard:order_detail', order_number=order_number)


@staff_member_required
@require_capability('orders.write')
def order_fulfill(request: HttpRequest, order_number: str) -> HttpResponse:
    """Record one parcel of an order: the units in it and its tracking
    (orders.fulfilment). The parcel that completes the order ships it."""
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
                return redirect('admin_dashboard:order_detail', order_number=order.order_number)
    else:
        form = FulfillmentForm(order=order)
    return render(
        request,
        'admin_dashboard/order_fulfill.html',
        {
            'form': form,
            'order': order,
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
                return redirect('admin_dashboard:order_detail', order_number=order.order_number)
    else:
        form = RefundForm(order=order)
    return render(
        request,
        'admin_dashboard/order_refund.html',
        {
            'form': form,
            'order': order,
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
    return redirect('admin_dashboard:order_detail', order_number=order_number)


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
    items = list(order.items.all())
    shipment = None
    wanted = request.GET.get('fulfillment', '')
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
    return render(
        request,
        'admin_dashboard/order_packing_slip.html',
        {
            'order': order,
            'seller': _seller(),
            'shipment': shipment,
            'covers': covers,
            'lines': lines,
            'not_packed': not_packed,
        },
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

    qs = _narrowed(Order.objects.all(), request.GET)
    search = request.GET.get('q', '').strip()[:80]
    if search:
        qs = qs.filter(order_number__icontains=search) | qs.filter(email__icontains=search)
    return _orders_csv(qs)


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
    ``export`` (CSV of the selected orders).
    """
    if request.method != 'POST':
        return redirect('admin_dashboard:orders')
    from plugins.installed.orders.models import Order

    action = (request.POST.get('action') or '').strip()
    ids = _bulk_ids(request)
    if not ids:
        messages.warning(request, 'No orders selected.')
        return redirect('admin_dashboard:orders')

    qs = Order.objects.filter(pk__in=ids)
    count = qs.count()
    if count == 0:
        messages.warning(request, 'No matching orders found.')
        return redirect('admin_dashboard:orders')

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
    else:
        messages.warning(request, f'Unknown action: {action!r}.')
    return redirect('admin_dashboard:orders')
