"""The order page's "Edit items" screen (orders/editing.py)."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core.authz import require_capability

#: Linda does the same through her tool (scripts/check_agent_coverage.py).
AGENT_TOOLS = {'order_edit': 'orders.edit_lines'}

#: Rows the form offers for goods to add; another save adds more.
ADD_ROWS = 3


def _posted(request, lines) -> tuple[dict, list[dict]]:
    """The quantities and the goods to add, as the form posted them."""
    quantities = {}
    for item in lines:
        raw = (request.POST.get(f'qty_{item.pk}') or '').strip()
        if raw != '':
            quantities[str(item.pk)] = raw
    add = []
    for row in range(ADD_ROWS):
        sku = (request.POST.get(f'add_sku_{row}') or '').strip()
        if sku:
            add.append({'sku': sku, 'quantity': request.POST.get(f'add_qty_{row}') or 1})
    return quantities, add


@staff_member_required
@require_capability('orders.write')
@require_http_methods(['GET', 'POST'])
def order_edit(request, order_number: str):
    """Change the goods of an order nobody has paid and nothing was sent from."""
    from plugins.installed.orders.editing import (  # noqa: PLC0415
        EditError,
        edit_order,
        editable_lines,
        editable_reason,
        notify_default,
    )
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    order = get_object_or_404(Order, order_number=order_number)
    back = reverse('admin_dashboard:order_detail', args=[order.order_number])
    lines = editable_lines(order)
    error = ''
    if request.method == 'POST':
        quantities, add = _posted(request, lines)
        try:
            done = edit_order(
                order,
                quantities=quantities,
                add=add,
                shipping=request.POST.get('shipping'),
                note=request.POST.get('note', ''),
                actor=request.user,
                notify='notify' in request.POST,
            )
        except EditError as e:
            error = str(e)
        else:
            messages.success(
                request,
                f'Order #{order.order_number} updated: {done.previous_total} → {order.total}.',
            )
            return redirect(back)
    fixed = [item for item in order.items.all() if item not in lines]
    return render(
        request,
        'orders/dashboard/order_edit.html',
        {
            'order': order,
            'lines': lines,
            'fixed_lines': fixed,
            'reason': editable_reason(order),
            'error': error,
            'posted': request.POST if request.method == 'POST' else None,
            'add_rows': range(ADD_ROWS),
            'notify': 'notify' in request.POST if request.method == 'POST' else notify_default(),
            'back_url': back,
            'active_nav': 'orders',
        },
        status=400 if error else 200,
    )


def order_panel(value, order=None, request=None, **_):
    """ORDER_DETAIL_PANELS: the way to the edit screen, on an order that can be edited."""
    if order is None or not isinstance(value, list):
        return value
    from django.template.loader import render_to_string  # noqa: PLC0415

    from plugins.installed.orders.editing import editable_reason  # noqa: PLC0415

    if editable_reason(order):
        return value
    html = render_to_string(
        'orders/dashboard/order_edit_panel.html',
        {'edit_url': reverse('orders_dashboard:order_edit', args=[order.order_number])},
    )
    return [*value, {'label': 'Items', 'html': html, 'priority': 15}]
