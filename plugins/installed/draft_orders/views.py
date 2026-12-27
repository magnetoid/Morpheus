"""Dashboard views for draft orders."""

from __future__ import annotations

from core.authz import require_capability
from core.plain_errors import explain
from core.utils.countries import country_choices
from morpheus.app.views import (
    get_object_or_404,
    messages,
    redirect,
    render,
    staff_member_required,
)
from plugins.installed.draft_orders import services
from plugins.installed.draft_orders.models import DraftOrder, DraftOrderLine

AGENT_TOOLS = {
    'line_add': 'draft_orders.add_line',
    'line_delete': 'draft_orders.remove_line',
    'cancel': 'draft_orders.cancel',
    'convert': 'draft_orders.convert',
    'send_link': 'draft_orders.send_payment_link',
    'set_country': 'draft_orders.set_country',
}


def _editable(draft) -> bool:
    return draft.status not in ('converted', 'cancelled')


@staff_member_required
@require_capability('orders.read')
def index(request):
    drafts = DraftOrder.objects.select_related('customer', 'channel').order_by('-created_at')[:200]
    return render(request, 'draft_orders/index.html', {'drafts': drafts})


@staff_member_required
@require_capability('orders.read')
def detail(request, number: str):
    draft = get_object_or_404(DraftOrder, number=number)
    # Variants for the "add line" picker. Limit to active products to avoid
    # a 1000-option select; a real autocomplete is the next step up.
    variants: list = []
    try:
        from plugins.installed.catalog.models import ProductVariant

        variants = list(
            ProductVariant.objects.select_related('product')
            .filter(is_active=True, product__status='active')
            .order_by('product__name', 'name')[:500]
        )
    except Exception:  # noqa: BLE001 — catalog is a plugin too
        variants = []
    order = services.converted_order(draft)
    pay = {}
    if order is not None:
        from plugins.installed.payments import pay_link

        pay = {'state': pay_link.state(order), 'url': pay_link.pay_url(order)}
    return render(
        request,
        'draft_orders/detail.html',
        {
            'draft': draft,
            'variants': variants,
            'editable': _editable(draft),
            'order': order,
            'pay': pay,
            'countries': country_choices(),
            'country': (draft.shipping_address or {}).get('country', ''),
        },
    )


@staff_member_required
@require_capability('orders.write')
def line_add(request, number: str):
    draft = get_object_or_404(DraftOrder, number=number)
    if request.method != 'POST':
        return redirect(f'/dashboard/draft-orders/{draft.number}/')
    variant = None
    variant_id = (request.POST.get('variant') or '').strip()
    if variant_id:
        try:
            from plugins.installed.catalog.models import ProductVariant

            variant = ProductVariant.objects.select_related('product').get(pk=variant_id)
        except Exception:  # noqa: BLE001 — bad UUID, missing variant, plugin off
            variant = None
    try:
        line = services.add_line(
            draft,
            variant=variant,
            name=(request.POST.get('product_name') or '').strip(),
            sku=(request.POST.get('sku') or '').strip(),
            unit_price=(request.POST.get('unit_price') or '').strip() or None,
            quantity=(request.POST.get('quantity') or '1').strip(),
        )
    except ValueError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f'Added {line.quantity}× {line.product_name}.')
    return redirect(f'/dashboard/draft-orders/{draft.number}/')


@staff_member_required
@require_capability('orders.write')
def line_delete(request, number: str, line_id: str):
    draft = get_object_or_404(DraftOrder, number=number)
    if request.method == 'POST':
        line = get_object_or_404(DraftOrderLine, pk=line_id, draft=draft)
        try:
            services.remove_line(draft, line)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, 'Line removed.')
    return redirect(f'/dashboard/draft-orders/{draft.number}/')


@staff_member_required
@require_capability('orders.write')
def cancel(request, number: str):
    draft = get_object_or_404(DraftOrder, number=number)
    if request.method == 'POST' and _editable(draft):
        try:
            services.cancel_draft(draft)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f'Draft #{draft.number} cancelled.')
    return redirect(f'/dashboard/draft-orders/{draft.number}/')


@staff_member_required
@require_capability('orders.write')
def convert(request, number: str):
    draft = get_object_or_404(DraftOrder, number=number)
    if request.method == 'POST':
        if not draft.lines.exists():
            messages.error(request, 'Add at least one line before converting.')
            return redirect(f'/dashboard/draft-orders/{draft.number}/')
        services.recalc(draft)
        try:
            order = services.convert_to_order(draft)
        except Exception as exc:  # noqa: BLE001 — e.g. not enough stock; nothing was created
            messages.error(request, explain(exc, 'Could not create the order', say=(ValueError,)))
            return redirect(f'/dashboard/draft-orders/{draft.number}/')
        return redirect(f'/dashboard/orders/{order.order_number}/')
    return redirect(f'/dashboard/draft-orders/{draft.number}/')


@staff_member_required
@require_capability('orders.write')
def send_link(request, number: str):
    """Email the customer the link to pay: converts an open draft first."""
    draft = get_object_or_404(DraftOrder, number=number)
    if request.method == 'POST':
        try:
            order = services.send_payment_link(draft)
        except services.PaymentLinkError as exc:
            messages.error(request, str(exc))
        except Exception as exc:  # noqa: BLE001 — e.g. not enough stock; nothing was created
            messages.error(request, explain(exc, 'Could not create the order', say=(ValueError,)))
        else:
            messages.success(
                request, f'Payment link for order #{order.order_number} sent to {order.email}.'
            )
    return redirect(f'/dashboard/draft-orders/{draft.number}/')


@staff_member_required
@require_capability('orders.write')
def set_country(request, number: str):
    """Where the draft goes (a book may be sold only in some countries)."""
    draft = get_object_or_404(DraftOrder, number=number)
    if request.method == 'POST':
        try:
            services.set_country(draft, request.POST.get('country'))
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, 'Country saved.')
    return redirect(f'/dashboard/draft-orders/{draft.number}/')
