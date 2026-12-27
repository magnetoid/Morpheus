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
    """Every request, newest first, new ones on top; ``?waiting=1`` lists
    those still to price."""
    from plugins.installed.quote_requests.models import QuoteRequest

    rows = QuoteRequest.objects.all()
    only = request.GET.get('waiting') == '1'
    if only:
        rows = waiting(rows)
    rows = list(
        rows.select_related('product', 'quote').order_by(
            # 'new' sorts after 'closed' by its letters, so name the order.
            '-created_at'
        )[:300]
    )
    rows.sort(key=lambda r: r.state != 'new')
    names = _countries()
    for row in rows:
        row.country_name = names.get(row.country, row.country)
    return render(request, 'quote_requests/dashboard/list.html', {'rows': rows, 'only': only})


def waiting(qs):
    """Requests nobody has priced or closed. Sending the quote does not touch the
    request, so its draft says whether it still waits."""
    from django.db.models import Q

    return qs.filter(state='new').filter(Q(quote__isnull=True) | Q(quote__state='draft'))


def on_today(value, **kwargs):
    """DASHBOARD_TODAY: requests nobody has priced or closed."""
    from core.today import item, plural
    from plugins.installed.quote_requests.models import QuoteRequest

    n = waiting(QuoteRequest.objects.all()).count()
    value.append(
        item(
            'quote_requests.new',
            plural(n, 'quote to prepare', 'quotes to prepare'),
            n,
            f'{LIST}?waiting=1',
            capability='b2b.read',
            tone='warn',
            icon='message-square',
        )
    )
    return value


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
