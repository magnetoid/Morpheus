import logging

from morpheus.app import Plugin
from morpheus.core import events

logger = logging.getLogger('morpheus.customers')


class CustomersPlugin(Plugin):
    name = 'customers'
    label = 'Customers'
    version = '1.0.0'
    description = 'Customer accounts, addresses, and authentication.'
    has_models = True

    def ready(self):
        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_graphql_extension('plugins.installed.customers.graphql.queries')
        self.register_graphql_extension('plugins.installed.customers.graphql.mutations')
        # Allauth's signup signal is bridged onto the hook bus in signals.py —
        # importing it here registers the `@receiver(user_signed_up)`.
        from plugins.installed.customers import signals  # noqa

        self.register_hook(events.RESTORE_LOSSES, self.on_restore_losses, priority=20)
        # Who is in an RFM segment, for a newsletter campaign's audience (C2).
        from plugins.installed.customers.segment_emails import on_segment_emails  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_SEGMENT_EMAILS, on_segment_emails, priority=50)

        # Nightly RFM re-scoring (04:30 — before the dynamics 3:30/4:00 jobs have
        # long finished and orders have settled). Fires CUSTOMER_SEGMENT_CHANGED.
        from celery.schedules import crontab  # noqa: PLC0415

        self.register_celery_tasks('plugins.installed.customers.tasks')
        self.register_celery_beat(
            'customers:recompute_rfm',
            {'task': 'customers.recompute_rfm', 'schedule': crontab(hour=4, minute=30)},
        )

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Customers and staff (by email, name, username, phone or company) in the
        dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.customers.models import Customer

        def label(c):
            return f'{c.first_name} {c.last_name}'.strip() or c.email

        def hint(c):
            parts = (
                c.email if label(c) != c.email else '',
                c.company,
                'staff' if c.is_staff else '',
            )
            return ' · '.join(x for x in parts if x)

        return ds.add(
            value,
            Customer.objects.order_by('-date_joined'),
            query,
            words,
            fields=('email', 'first_name', 'last_name', 'username', 'phone', 'company'),
            text=('addresses__address_line1', 'addresses__city', 'addresses__phone'),
            section='Customers',
            kind='customer',
            icon='user',
            label=label,
            hint=hint,
            url=lambda c: f'/dashboard/customers/{c.pk}/',
        )

    def on_restore_losses(self, value, since=None, **kwargs):
        """RESTORE_LOSSES: the customers who signed up since the backup was made."""
        from django.contrib.auth import get_user_model  # noqa: PLC0415

        joined = get_user_model().objects.filter(date_joined__gt=since, is_staff=False)
        value.append({'label': 'customers signed up', 'count': joined.count()})
        return value

    def contribute_dashboard_pages(self) -> list:
        from morpheus.app import DashboardPage  # noqa: PLC0415

        return [
            DashboardPage(
                label='Segments',
                slug='segments',
                view='plugins.installed.customers.views_rfm.segments_dashboard',
                icon='users',
                section='customers',
                order=20,
            ),
        ]

    def contribute_agent_tools(self) -> list:
        from plugins.installed.customers.agent_tools import (  # noqa: PLC0415
            customers_get_tool,
            customers_search_tool,
        )
        from plugins.installed.customers.write_tools import (  # noqa: PLC0415
            customers_create_tool,
            customers_delete_address_tool,
            customers_save_address_tool,
            customers_update_tool,
        )

        return [
            customers_search_tool,
            customers_get_tool,
            customers_create_tool,
            customers_update_tool,
            customers_save_address_tool,
            customers_delete_address_tool,
        ]
