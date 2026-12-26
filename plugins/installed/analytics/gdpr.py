"""analytics' slice of the GDPR export and erasure: visits and what was done in them."""

from __future__ import annotations

COVERS = {'AnalyticsSession', 'AnalyticsEvent'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.analytics.models import (  # noqa: PLC0415
        AnalyticsEvent,
        AnalyticsSession,
    )

    value['activity.json'] = {
        'devices': list(
            AnalyticsSession.objects.filter(customer=customer).values(
                'device', 'user_agent', 'referrer', 'landing_url', 'geo_location'
            )
        ),
        'events': list(
            AnalyticsEvent.objects.filter(customer=customer).values(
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

    AnalyticsSession.objects.filter(customer=customer).update(
        user_agent='',
        ip_hash='',
        cross_device_id='',
        device_specs={},
        geo_location={},
        customer=None,
    )
    AnalyticsEvent.objects.filter(customer=customer).update(
        search_query='', error_context={}, customer=None
    )
