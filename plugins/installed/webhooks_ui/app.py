"""Webhooks UI plugin manifest."""

from __future__ import annotations

from morpheus.app import DashboardPage, Plugin, SettingsPanel
from morpheus.core import events


def _take_delivery(value, endpoint=None, event_name='', payload=None, **_):
    """WEBHOOK_DELIVER: log the delivery and queue it (retries, dead-letter,
    replay). Core decided when and to whom; this only delivers."""
    if value or endpoint is None:
        return value
    from plugins.installed.webhooks_ui.services import enqueue_delivery

    enqueue_delivery(endpoint=endpoint, event_name=event_name, payload=payload or {})
    return True


class WebhooksUiPlugin(Plugin):
    name = 'webhooks_ui'
    label = 'Webhooks'
    version = '1.0.0'
    description = (
        'Merchant-facing CRUD for WebhookEndpoint + a delivery log with '
        'retry/replay for failed deliveries. Adds a celery task that signs '
        "and POSTs payloads with HMAC-SHA256. Takes each delivery core's "
        'dispatcher makes, so every attempt is logged and replayable.'
    )
    has_models = True
    config_fresh_s = 60  # the worker follows a changed retry schedule

    def ready(self) -> None:
        from plugins.installed.webhooks_ui import gdpr

        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)
        self.register_urls(
            'plugins.installed.webhooks_ui.urls',
            prefix='dashboard/webhooks/',
            namespace='webhooks_ui',
        )
        self.register_celery_tasks('plugins.installed.webhooks_ui.tasks')

        self.register_celery_beat(
            'webhooks_ui.send_due_retries',
            {'task': 'webhooks_ui.send_due_retries', 'schedule': 60},
        )

        # Core's dispatcher is the only trigger (after commit, honours '*');
        # this app takes each delivery so the merchant keeps the log and replay.
        self.register_hook(events.WEBHOOK_DELIVER, _take_delivery, priority=50)
        from plugins.installed.webhooks_ui.views import on_today  # noqa: PLC0415

        self.register_hook(events.DASHBOARD_TODAY, on_today, priority=80)

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Webhook endpoints (by name or address) in the dashboard's search box."""
        from core.models import WebhookEndpoint
        from plugins import dashboard_search as ds
        from plugins.installed.webhooks_ui.models import WebhookDelivery

        ds.add(
            value,
            WebhookDelivery.objects.select_related('endpoint').order_by('-created_at'),
            query,
            words,
            fields=('event_name', 'error_message'),
            section='Webhooks',
            kind='webhook_delivery',
            icon='send',
            capability='system.read',
            label=lambda d: d.event_name,
            hint=lambda d: ' · '.join(x for x in ('Delivery', d.status, d.error_message[:80]) if x),
            url=lambda d: ds.one('/dashboard/webhooks/deliveries/', d),
        )
        ds.create(
            value, words, 'New webhook', '/dashboard/webhooks/new/', capability='system.write'
        )
        return ds.add(
            value,
            WebhookEndpoint,
            query,
            words,
            fields=('name', 'url'),
            section='Webhooks',
            kind='webhook',
            icon='webhook',
            capability='system.write',
            label=lambda w: w.name or w.url,
            hint=lambda w: w.url,
            url=lambda w: f'/dashboard/webhooks/{w.pk}/edit/',
        )

    def get_config_schema(self) -> dict:
        from plugins.installed.webhooks_ui.tasks import RETRY_MINUTES

        return {
            'type': 'object',
            'properties': {
                'retry_minutes': {
                    'type': 'array',
                    'items': {'type': 'integer', 'minimum': 1, 'maximum': 10080},
                    'maxItems': 12,
                    'default': list(RETRY_MINUTES),
                    'title': 'Minutes to wait before each retry',
                    'description': (
                        'A delivery the other system did not accept is sent again after '
                        'each of these waits, then marked as dead. Leave it empty to '
                        'send once only.'
                    ),
                },
            },
        }

    def contribute_settings_panel(self):
        return SettingsPanel(
            label='Webhook retries',
            description='How long to keep sending a delivery the other system did not accept.',
            schema=self.get_config_schema(),
            category='developer',
        )

    def contribute_agent_tools(self) -> list:
        from plugins.installed.webhooks_ui.agent_tools import replay_tool

        return [replay_tool]

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Webhooks',
                slug='endpoints',
                view='plugins.installed.webhooks_ui.views.endpoints_list',
                icon='webhook',
                section='developer',
                order=10,
                nav='settings',
                hint='Endpoints that receive store events',
            ),
            DashboardPage(
                label='Deliveries',
                slug='deliveries',
                view='plugins.installed.webhooks_ui.views.deliveries_list',
                icon='list',
                section='developer',
                order=20,
                nav='settings',
                hint='Every webhook sent, with its response',
            ),
        ]
