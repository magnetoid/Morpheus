"""Quote requests in the dashboard (Orders → Quote requests), v0.228.0."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from core.authz import require_capability

AGENT_TOOLS = {
    'request_close': 'quote_requests.close',
}

LIST = '/dashboard/apps/quote_requests/requests/'


def _countries() -> dict:
    from core.utils.countries import country_choices

    return dict(country_choices())


@staff_member_required
@require_capability('b2b.read')
def requests(request):
    """Every request, newest first; new ones on top."""
    from plugins.installed.quote_requests.models import QuoteRequest

    rows = list(
        QuoteRequest.objects.select_related('product', 'quote').order_by(
            # 'new' sorts after 'closed' by its letters, so name the order.
            '-created_at'
        )[:300]
    )
    rows.sort(key=lambda r: r.state != 'new')
    names = _countries()
    for row in rows:
        row.country_name = names.get(row.country, row.country)
    return render(request, 'quote_requests/dashboard/list.html', {'rows': rows})


@staff_member_required
@require_capability('b2b.read')
def request_detail(request, request_id):
    from plugins.installed.b2b import quotes
    from plugins.installed.quote_requests.models import QuoteRequest

    row = get_object_or_404(QuoteRequest.objects.select_related('product', 'quote'), pk=request_id)
    row.country_name = _countries().get(row.country, row.country)
    return render(
        request,
        'quote_requests/dashboard/detail.html',
        {
            'row': row,
            'quotes_off': not quotes.enabled(),
            'list_url': LIST,
            'breadcrumb_trail': [{'label': row.name}],
        },
    )


@staff_member_required
@require_capability('b2b.write')
@require_POST
def request_close(request, request_id):
    from plugins.installed.quote_requests.models import QuoteRequest

    row = get_object_or_404(QuoteRequest, pk=request_id)
    row.state = 'closed'
    row.save(update_fields=['state'])
    messages.success(request, f'The request from {row.name} is closed.')
    return HttpResponseRedirect(LIST)
