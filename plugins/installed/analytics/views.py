"""Analytics HTTP surface: track beacon + dashboard pages."""

from __future__ import annotations

import contextlib
import json
import logging

from django.http import HttpResponse
from django.utils import timezone

from core.authz import require_capability
from morpheus.app.views import (
    HttpResponseBadRequest,
    JsonResponse,
    csrf_exempt,
    render,
    require_http_methods,
    staff_member_required,
)

logger = logging.getLogger('morpheus.analytics')


_ALLOWED_KINDS = {
    'pageview',
    'product_view',
    'search',
    'cart',
    'custom',
    'click',
    'form_submit',
    'scroll',
    'error',
    # NOTE: 'purchase'/'checkout'/'signup'/'login' are deliberately absent —
    # money/auth truth comes from server-side hooks only (order.placed,
    # checkout.started, customer.registered). A forged client event would
    # inflate revenue/conversion.
}

# Hard caps on beacon shape — anyone can POST to this endpoint, so we
# refuse to ingest oversized garbage rather than let a single visitor
# fill the events table with 10MB blobs.
_MAX_BODY_BYTES = 8192
_MAX_PAYLOAD_KEYS = 30
_MAX_PAYLOAD_VALUE_LEN = 1000
#: The longest one page is said to have been read: half an hour, the length of a visit's gap.
_MAX_DURATION_MS = 30 * 60 * 1000
#: Payload keys only the server writes: the cookieless visitor key, a page's
#: arrival, an event's origin, its order and a search's result count. A beacon
#: that sends one could add visitors, plant a traffic source or a purchase.
_SERVER_KEYS = ('v', 'arr', 'src', 'order', 'results')


@csrf_exempt
def custom_events_config(request):
    """Returns the list of active CustomEventConfig items for the frontend JS to attach listeners."""
    from plugins.installed.analytics.models import CustomEventConfig

    try:
        events = list(
            CustomEventConfig.objects.filter(is_active=True).values(
                'name', 'css_selector', 'url_pattern', 'event_kind'
            )
        )
        return JsonResponse({'events': events})
    except Exception:
        return JsonResponse({'events': []})


def _beacon_kind(body: dict, name: str) -> str:
    """The kind a beacon event is filed under: one the browser may claim, else custom.

    A pageview is the page's own hit (analytics/hit.js), once per page load; the
    tracker's leave event was filed as one on every tab switch.
    """
    if name == 'pageview':
        return 'pageview'
    kind = str(body.get('kind') or 'custom').strip()
    return kind if kind in _ALLOWED_KINDS and kind != 'pageview' else 'custom'


@csrf_exempt
@require_http_methods(['POST'])
def track_beacon(request):  # noqa: PLR0911, PLR0912 — guard-clause ladder (size/rate/shape checks)
    """Storefront JS calls this with `{name, kind?, url?, product_slug?, search_query?, scroll_depth?, duration_ms?, error_context?}`.

    Always returns 204 quickly. Recording is best-effort; never raises to caller.
    """
    if len(request.body or b'') > _MAX_BODY_BYTES:
        return HttpResponse(status=413)

    # Per-IP rate limit: open unauthenticated endpoint. Cache counter,
    # 120 events/min; race-tolerant (worst case a few extra slip through).
    # The visitor's own address: REMOTE_ADDR is the last proxy's, which put
    # every visitor of a store in one bucket.
    from core.ratelimit import client_ip  # noqa: PLC0415

    ip = client_ip(request) or 'unknown'
    rl_key = f'analytics:beacon-rl:{ip}'
    from django.core.cache import cache  # noqa: PLC0415

    cache.add(rl_key, 0, timeout=60)
    try:
        count = cache.incr(rl_key)
    except ValueError:  # key expired between add and incr
        count = 1
    if count > 120:
        return HttpResponse(status=429)

    try:
        body = (
            json.loads(request.body or b'{}')
            if request.content_type == 'application/json'
            else dict(request.POST.items())
        )
    except json.JSONDecodeError:
        return HttpResponseBadRequest('Invalid JSON')
    name = (body.get('name') or '').strip()[:120]
    if not name:
        return HttpResponseBadRequest('Missing name')

    kind = _beacon_kind(body, name)
    from core.utils.crawlers import is_crawler_user_agent  # noqa: PLC0415

    if is_crawler_user_agent(request.META.get('HTTP_USER_AGENT', '')):
        return HttpResponse(status=204)  # a crawler that runs scripts is not a visitor

    payload = {
        k: (v[:_MAX_PAYLOAD_VALUE_LEN] if isinstance(v, str) else v)
        for k, v in body.items()
        if k
        not in (
            'name',
            'kind',
            'url',
            'product_slug',
            'search_query',
            'scroll_depth',
            'duration_ms',
            'error_context',
            'is_realtime',
            'referrer',
            *_SERVER_KEYS,
        )
    }
    if len(payload) > _MAX_PAYLOAD_KEYS:
        return HttpResponseBadRequest('Too many payload keys')

    try:
        from plugins.installed.analytics.services import (  # noqa: PLC0415
            get_or_create_session,
            page_arrival,
            record_event,
            should_track_request,
        )

        # A 204 has no body; gunicorn drops one and logs a warning for every hit.
        response = HttpResponse(status=204)
        # Skip staff/admin browsing so it doesn't pollute customer analytics.
        if should_track_request(request):
            # The beacon posts from the page: the page's address and its own
            # referrer describe the visit, not this request's.
            session = get_or_create_session(
                request,
                response=response,
                referrer=str(body.get('referrer') or '')[:500] if name == 'pageview' else '',
                landing=str(body.get('url') or '')[:500],
            )

            # Extract new metrics
            scroll_depth = None
            if body.get('scroll_depth') is not None:
                with contextlib.suppress(ValueError, TypeError, OverflowError):
                    scroll_depth = max(0, min(int(body.get('scroll_depth')), 100))

            duration_ms = None
            if body.get('duration_ms') is not None:
                with contextlib.suppress(ValueError, TypeError, OverflowError):
                    duration_ms = max(0, min(int(body.get('duration_ms')), _MAX_DURATION_MS))

            error_context = body.get('error_context') or {}
            if isinstance(error_context, str):
                try:
                    error_context = json.loads(error_context)
                except json.JSONDecodeError:
                    error_context = {'raw': error_context}

            is_realtime = bool(body.get('is_realtime', False))
            if name == 'pageview':
                # Where a visit that starts on this page came from.
                payload['arr'] = page_arrival(
                    request,
                    referrer=str(body.get('referrer') or '')[:500],
                    landing=str(body.get('url') or '')[:500],
                    session=session,
                )

            record_event(
                name=name,
                kind=kind,
                request=request,
                session=session,
                url=(body.get('url') or '')[:500],
                product_slug=(body.get('product_slug') or '')[:200],
                search_query=(body.get('search_query') or '')[:200],
                payload=payload,
                scroll_depth=scroll_depth,
                duration_ms=duration_ms,
                error_context=error_context,
                is_realtime=is_realtime,
            )
        return response
    except Exception as e:  # noqa: BLE001 — beacon must never error
        logger.warning('analytics: beacon failed: %s', e)
        return HttpResponse(status=204)


@staff_member_required
@require_capability('analytics.read')
def export_data(request):
    """Export analytics data in CSV/JSON format."""
    import csv

    from plugins.installed.analytics.services import (
        summary_for,
        top_products,
    )

    format_type = request.GET.get('format', 'csv')
    days = int(request.GET.get('days', 30))

    summary = summary_for(days=days)
    products = top_products(days=days, limit=100)

    if format_type == 'json':
        response = JsonResponse({'summary': summary, 'top_products': products})
        response['Content-Disposition'] = f'attachment; filename="analytics_export_{days}d.json"'
        return response

    # CSV Default
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="analytics_export_{days}d.csv"'

    writer = csv.writer(response)
    writer.writerow(['Metric', 'Value'])
    for key, value in summary.items():
        writer.writerow([key, str(value)])

    writer.writerow([])
    writer.writerow(['Top Products'])
    writer.writerow(['Product Slug', 'Views'])
    for p in products:
        writer.writerow([p['product_slug'], p['views']])

    return response


@staff_member_required
@require_capability('analytics.read')
def overview(request):
    from plugins.installed.analytics.services import (  # noqa: PLC0415
        agent_activity,
        predictive_trends,
        summary_for,
        top_products,
    )
    from plugins.installed.analytics.traffic import (  # noqa: PLC0415
        METRICS,
        chart_for,
        named_products,
        top_pages,
        traffic_report,
    )
    from plugins.installed.analytics.visits import sources_report  # noqa: PLC0415

    days = _days(request)
    report = traffic_report(days=days, metric=request.GET.get('metric') or 'visits')
    return render(
        request,
        'analytics/overview.html',
        {
            'summary': summary_for(days=days),
            'report': report,
            'chart': chart_for(report),
            'metrics': METRICS.items(),
            'periods': _PERIODS,
            'breakdowns': [
                {
                    'title': title,
                    'by': by,
                    'rows': sources_report(days=days, by=by, limit=6)['rows'],
                }
                for by, title in (
                    ('channel', 'Where visits came from'),
                    ('country', 'Countries'),
                    ('device', 'Devices'),
                )
            ],
            'top_pages': top_pages(days=days, limit=10),
            'top_products': named_products(top_products(days=days, limit=10)),
            'agent_activity': agent_activity(days=days),
            'forecast': predictive_trends(days=days),
            'days': days,
            'geo_credit': _geo_credit(),
            'active_nav': 'analytics',
        },
    )


def _geo_credit() -> bool:
    """Whether countries come from the store's own database, whose licence
    (DB-IP, CC BY 4.0) asks for a credit beside what it fills."""
    from core import geo  # noqa: PLC0415

    return geo.in_use()


#: The periods the Sources and Search terms pages offer.
_PERIODS = ((1, 'Today'), (7, '7 days'), (30, '30 days'), (90, '90 days'))


def _days(request) -> int:
    try:
        days = int(request.GET.get('days') or 30)
    except ValueError:
        days = 30
    return days if days in dict(_PERIODS) else 30


@staff_member_required
@require_capability('analytics.read')
def sources_view(request):
    """Where visits came from, each visit under its own first page."""
    from plugins.installed.analytics.visits import DIMENSIONS, sources_report  # noqa: PLC0415

    days = _days(request)
    report = sources_report(days=days, by=request.GET.get('by') or 'channel')
    return render(
        request,
        'analytics/sources.html',
        {
            'report': report,
            'days': days,
            'periods': _PERIODS,
            'dimensions': [(key, label) for key, (label, _cols) in DIMENSIONS.items()],
            'by_label': DIMENSIONS[report['by']][0],
            'geo_credit': _geo_credit(),
            'active_nav': 'analytics',
        },
    )


@staff_member_required
@require_capability('analytics.read')
def search_terms_view(request):
    """What shoppers searched for, what found nothing and what led to an order."""
    from plugins.installed.analytics.services import no_results_by_filter  # noqa: PLC0415
    from plugins.installed.analytics.visits import search_terms  # noqa: PLC0415

    days = _days(request)
    return render(
        request,
        'analytics/search_terms.html',
        {
            'days': days,
            'periods': _PERIODS,
            'top': search_terms(days=days, kind='top', limit=25),
            'no_results': search_terms(days=days, kind='no_results', limit=25),
            'no_results_by_filter': no_results_by_filter(days=days, limit=25),
            'led_to_sale': search_terms(days=days, kind='led_to_sale', limit=25),
            'active_nav': 'analytics',
        },
    )


def _minutes(request) -> int:
    try:
        return max(1, min(int(request.GET.get('minutes') or 30), 120))
    except ValueError:
        return 30


@staff_member_required
@require_capability('analytics.read')
def realtime(request):
    from plugins.installed.analytics.services import real_time  # noqa: PLC0415

    return render(
        request,
        'analytics/realtime.html',
        {
            'data': real_time(minutes=_minutes(request)),
            'active_nav': 'analytics',
        },
    )


@staff_member_required
@require_capability('analytics.read')
def funnel_view(request):
    """A preset funnel (?preset=, ANALYTICS_FUNNELS) or the steps in ?steps=.

    The page opens on the preset an app marks default (bookings, on a travel
    store that sells no goods), else the shop's: visited → viewed a product →
    added to cart → started checkout → ordered.

    Augmented (sprint #4): per-step drop-off detail + period comparison
    so engineers can see *which* transition is the worst and whether
    the overall funnel is improving over time, not just the snapshot.
    """
    from plugins.installed.analytics.services import (  # noqa: PLC0415
        default_funnel,
        funnel_for,
        funnel_presets,
    )
    from plugins.installed.analytics.services_cohorts import (  # noqa: PLC0415
        period_comparison,
        step_dropoffs,
    )

    presets = funnel_presets()
    raw = (request.GET.get('steps') or '').strip()
    preset = None
    if raw:
        steps = [s.strip() for s in raw.split(',') if s.strip()]
    else:
        wanted = (request.GET.get('preset') or '').strip()
        preset = next((p for p in presets if p['key'] == wanted), None) or default_funnel(presets)
        steps = preset['steps']
    days = int(request.GET.get('days', 30) or 30)
    rows = funnel_for(steps=steps, days=days)
    # Compute conversion percentages relative to step 1.
    base = rows[0]['sessions'] if rows else 0
    for r in rows:
        r['pct'] = round((100.0 * r['sessions'] / base), 1) if base else 0.0
    return render(
        request,
        'analytics/funnel.html',
        {
            'rows': rows,
            'steps': [r['step'] for r in rows],
            'custom_steps': raw,
            'preset': preset,
            'presets': presets,
            'days': days,
            'dropoffs': step_dropoffs(steps=steps, days=days),
            'comparison': period_comparison(days=days),
            'active_nav': 'analytics',
        },
    )


@staff_member_required
@require_capability('analytics.read')
def cohort_view(request):
    """Weekly cohort retention table — % of customers signing up in
    week W who placed an order in week W+N, for N = 0..11.

    The single most important metric besides revenue: tells you
    whether each marketing dollar is buying recurring revenue or
    just one-time transactions.
    """
    from core.templatetags.morph import currency_symbol  # noqa: PLC0415
    from plugins.dropshipping.importer import store_currency  # noqa: PLC0415
    from plugins.installed.analytics.services_cohorts import compute_cohorts  # noqa: PLC0415
    from plugins.installed.orders.reports import net_sales  # noqa: PLC0415

    # One currency for the whole table: the one most orders carry. Cohort
    # cells sum only that currency's sales.
    currency = net_sales().currency or store_currency()
    metric = (request.GET.get('metric') or 'order').strip()
    if metric not in ('order', 'active', 'revenue'):
        metric = 'order'
    cohort_count = max(1, min(26, int(request.GET.get('cohorts', 8) or 8)))
    period_count = max(1, min(26, int(request.GET.get('periods', 12) or 12)))
    return render(
        request,
        'analytics/cohorts.html',
        {
            'cohort_data': compute_cohorts(
                cohort_count=cohort_count,
                period_count=period_count,
                metric=metric,
                currency=currency,
            ),
            'metric': metric,
            'currency_symbol': currency_symbol(currency),
            'cohort_count': cohort_count,
            'period_count': period_count,
            'active_nav': 'analytics',
        },
    )


@staff_member_required
@require_capability('analytics.read')
def realtime_json(request):
    """JSON feed for the realtime dashboard's auto-refresh."""
    from plugins.installed.analytics.services import real_time  # noqa: PLC0415

    data = real_time(minutes=_minutes(request))
    for r in data['recent']:
        # The page shows the same clock when it loads and when it refreshes.
        r['created_at'] = timezone.localtime(r['created_at']).strftime('%H:%M:%S')
    return JsonResponse(data)
