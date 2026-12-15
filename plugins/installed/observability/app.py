"""Observability plugin manifest."""

from __future__ import annotations

from morpheus.app import DashboardPage, Plugin
from morpheus.core import MorpheusEvents


class ObservabilityPlugin(Plugin):
    name = 'observability'
    label = 'Observability'
    version = '0.3.0'
    description = 'The audit-log surface and the error log.'
    has_models = True

    def ready(self) -> None:
        self.register_hook(MorpheusEvents.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_urls(
            'plugins.installed.observability.urls',
            prefix='dashboard/observability/',
            namespace='observability',
        )

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Errors (by message, page or class) and the audit log (by event, target or
        person) in the dashboard's search box."""
        from datetime import timedelta
        from urllib.parse import quote

        from django.utils import timezone

        from core.audit.models import AuditEvent
        from core.errors.models import ErrorEvent
        from plugins import dashboard_search as ds

        since = timezone.now() - timedelta(days=90)  # both logs grow without end
        ds.add(
            value,
            ErrorEvent.objects.defer('traceback')
            .filter(created_at__gte=since)
            .order_by('-created_at'),
            query,
            words,
            fields=('message', 'exception_class', 'path', 'request_id'),
            section='Errors',
            kind='error',
            icon='alert-triangle',
            capability='system.read',
            label=lambda e: (e.message or e.exception_class)[:120],
            hint=lambda e: ' · '.join(x for x in (e.exception_class, e.path) if x),
            url=lambda e: f'/dashboard/errors/{e.fingerprint}/',
        )
        return ds.add(
            value,
            AuditEvent.objects.filter(created_at__gte=since).order_by('-created_at'),
            query,
            words,
            fields=('event_type', 'target', 'actor_label'),
            section='Audit log',
            kind='audit',
            icon='scroll-text',
            capability='system.read',
            label=lambda e: e.event_type,
            hint=lambda e: ' · '.join(x for x in (e.target, e.actor_label) if x),
            url=lambda e: f'/dashboard/observability/audit/?q={quote(e.event_type)}',
        )

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Audit log',
                slug='audit',
                view='plugins.installed.observability.views.audit_log_view',
                icon='scroll-text',
                section='team',
                order=30,
                url='/dashboard/observability/audit/',
                hint='Who changed what, and when',
                nav='settings',
            ),
        ]
