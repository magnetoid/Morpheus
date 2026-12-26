"""analytics' slice of the GDPR export and erasure: visits and what was done in them."""

from __future__ import annotations

COVERS = {'AnalyticsSession', 'AnalyticsEvent'}


def _events(customer):
    """Hers by name, and what her visits recorded before she signed in: a visit taken
    over at sign-in keeps its earlier events without a customer."""
    from django.db.models import Q  # noqa: PLC0415

    from plugins.installed.analytics.models import (  # noqa: PLC0415
        AnalyticsEvent,
        AnalyticsSession,
    )

    visits = list(AnalyticsSession.objects.filter(customer=customer).values_list('pk', flat=True))
    return AnalyticsEvent.objects.filter(
        Q(customer=customer) | Q(session__in=visits, customer__isnull=True)
    )


def _without_query(model, ids, field):
    """An address keeps its path; what was typed into it goes."""
    rows = list(model.objects.filter(pk__in=ids, **{f'{field}__contains': '?'}))
    for row in rows:
        setattr(row, field, getattr(row, field).split('?', 1)[0])
    model.objects.bulk_update(rows, [field], batch_size=500)


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.analytics.models import AnalyticsSession  # noqa: PLC0415

    value['activity.json'] = {
        'devices': list(
            AnalyticsSession.objects.filter(customer=customer).values(
                'device', 'user_agent', 'referrer', 'landing_url', 'geo_location'
            )
        ),
        'events': list(
            _events(customer).values(
                'kind', 'name', 'url', 'product_slug', 'search_query', 'created_at'
            )
        ),
    }
    return value


def on_customer_anonymise(customer=None, **kwargs):
    """The counts stay; they no longer lead to anyone."""
    from plugins.installed.analytics.models import (  # noqa: PLC0415
        AnalyticsEvent,
        AnalyticsSession,
    )

    # Read before the visits lose their owner: they are how the earlier events are found.
    events = list(_events(customer).values_list('pk', flat=True))
    visits = list(AnalyticsSession.objects.filter(customer=customer).values_list('pk', flat=True))
    _without_query(AnalyticsEvent, events, 'url')
    _without_query(AnalyticsSession, visits, 'landing_url')
    AnalyticsSession.objects.filter(pk__in=visits).update(
        user_agent='',
        ip_hash='',
        cross_device_id='',
        device_specs={},
        geo_location={},
        customer=None,
    )
    AnalyticsEvent.objects.filter(pk__in=events).update(
        search_query='', error_context={}, customer=None
    )
