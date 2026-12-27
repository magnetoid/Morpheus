"""Webhooks dashboard pages (admin-only)."""

from __future__ import annotations

import secrets
from datetime import timedelta

from django.utils import timezone

from core.authz import require_capability
from morpheus.app.views import get_object_or_404, redirect, render, staff_member_required
from plugins import dashboard_search as ds
from plugins.installed.webhooks_ui.services import REPLAYABLE, replay, unknown_events

#: What Linda calls for each of these (scripts/check_agent_coverage.py).
AGENT_TOOLS = {
    'delivery_replay': 'webhooks.replay',
    'deliveries_replay': 'webhooks.replay',
}


def _events_typed(request) -> list[str]:
    return [e.strip() for e in (request.POST.get('events') or '').split(',') if e.strip()]


def _refused(request, endpoint, unknown: dict[str, str]):
    """The form again, with what was typed and what is wrong with it."""
    return render(
        request,
        'webhooks_ui/edit.html',
        {
            'endpoint': endpoint,
            'typed': request.POST,
            'unknown_events': unknown,
            'active_nav': 'webhooks',
        },
        status=400 if request.headers.get('X-Requested-With') == 'XMLHttpRequest' else 200,
    )


@staff_member_required
@require_capability('system.read')
def endpoints_list(request):
    from core.models import WebhookEndpoint

    endpoints = WebhookEndpoint.objects.all().order_by('-created_at')
    return render(
        request,
        'webhooks_ui/list.html',
        {
            'endpoints': endpoints,
            'active_nav': 'webhooks',
        },
    )


@staff_member_required
@require_capability('system.write')
def endpoint_create(request):
    from core.models import WebhookEndpoint

    if request.method == 'POST':
        unknown = unknown_events(_events_typed(request))
        if unknown:
            return _refused(request, None, unknown)
        WebhookEndpoint.objects.create(
            name=request.POST.get('name', 'Webhook')[:100],
            url=request.POST.get('url', '')[:500],
            secret=secrets.token_urlsafe(32),
            events=_events_typed(request),
            is_active=True,
        )
        return redirect('webhooks_ui:endpoints_list')
    return render(request, 'webhooks_ui/edit.html', {'endpoint': None, 'active_nav': 'webhooks'})


@staff_member_required
@require_capability('system.write')
def endpoint_edit(request, endpoint_id):
    from core.models import WebhookEndpoint

    endpoint = get_object_or_404(WebhookEndpoint, id=endpoint_id)
    if request.method == 'POST':
        unknown = unknown_events(_events_typed(request), already=endpoint.events or [])
        if unknown:
            return _refused(request, endpoint, unknown)
        endpoint.name = request.POST.get('name', endpoint.name)[:100]
        endpoint.url = request.POST.get('url', endpoint.url)[:500]
        endpoint.events = _events_typed(request)
        endpoint.is_active = bool(request.POST.get('is_active'))
        endpoint.save()
        return redirect('webhooks_ui:endpoints_list')
    return render(
        request, 'webhooks_ui/edit.html', {'endpoint': endpoint, 'active_nav': 'webhooks'}
    )


@staff_member_required
@require_capability('system.write')
def endpoint_delete(request, endpoint_id):
    from core.models import WebhookEndpoint

    endpoint = get_object_or_404(WebhookEndpoint, id=endpoint_id)
    if request.method == 'POST':
        endpoint.delete()
    return redirect('webhooks_ui:endpoints_list')


def _filtered(params):
    """The deliveries the page's filters name: endpoint, event, status."""
    import uuid

    from plugins.installed.webhooks_ui.models import WebhookDelivery

    rows = WebhookDelivery.objects.all()
    if params.get('endpoint'):
        try:
            rows = rows.filter(endpoint_id=uuid.UUID(params['endpoint']))
        except ValueError:
            return rows.none()
    if params.get('event'):
        rows = rows.filter(event_name=params['event'].strip())
    if params.get('status'):
        rows = rows.filter(status=params['status'])
    if str(params.get('days') or '').isdigit():
        since = timezone.now() - timedelta(days=min(int(params['days'][:4]), 3650))
        rows = rows.filter(created_at__gte=since)
    return rows


#: A delivery given up on is asked about for this long.
GIVEN_UP_DAYS = 7


def on_today(value, **kwargs):
    """DASHBOARD_TODAY: deliveries this week that ran out of retries."""
    from core.today import item, plural

    params = {'status': 'dlq', 'days': str(GIVEN_UP_DAYS)}
    n = _filtered(params).count()
    value.append(
        item(
            'webhooks.given_up',
            plural(n, 'webhook that never arrived', 'webhooks that never arrived'),
            n,
            f'/dashboard/webhooks/deliveries/?status=dlq&days={GIVEN_UP_DAYS}',
            capability='system.read',
            tone='danger',
            hint='Every retry failed; you can send them again.',
            icon='webhook',
        )
    )
    return value


@staff_member_required
@require_capability('system.read')
def deliveries_list(request):
    from core.models import WebhookEndpoint
    from plugins.installed.webhooks_ui.models import WebhookDelivery

    rows = ds.only(request, _filtered(request.GET))
    return render(
        request,
        'webhooks_ui/deliveries.html',
        {
            'deliveries': rows.select_related('endpoint').order_by('-created_at')[:200],
            'endpoints': WebhookEndpoint.objects.order_by('name'),
            'statuses': WebhookDelivery.STATUS_CHOICES,
            'chosen': {k: request.GET.get(k, '') for k in ('endpoint', 'event', 'status', 'days')},
            'replayable': rows.filter(status__in=REPLAYABLE).count(),
            'active_nav': 'webhooks',
        },
    )


@staff_member_required
@require_capability('system.write')
def delivery_replay(request, delivery_id):
    """Send one failed delivery again, from its first attempt. POST only."""
    from plugins.installed.webhooks_ui.models import WebhookDelivery

    get_object_or_404(WebhookDelivery, id=delivery_id)
    if request.method == 'POST':
        replay(WebhookDelivery.objects.filter(pk=delivery_id))
    return redirect('webhooks_ui:deliveries_list')


@staff_member_required
@require_capability('system.write')
def deliveries_replay(request):
    """Send every failed delivery the page's filters show again. POST only."""
    from django.contrib import messages

    if request.method == 'POST':
        sent = replay(_filtered(request.POST))
        messages.success(request, f'{sent} deliveries are being sent again.')
    return redirect('webhooks_ui:deliveries_list')
