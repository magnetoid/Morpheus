"""Draft Orders plugin manifest."""

from __future__ import annotations

import logging

from morpheus.app import DashboardPage, Plugin
from morpheus.core import events

logger = logging.getLogger('morpheus.draft_orders')


class DraftOrdersPlugin(Plugin):
    name = 'draft_orders'
    label = 'Draft Orders'
    version = '1.1.0'
    description = (
        'Staff-built draft orders / quotes that can be priced, sent to the '
        'customer as a link to pay, or converted to a real order. '
        'A Drafts tab in the Orders section — drafts live next to real orders.'
    )
    has_models = True
    requires = ['orders', 'payments']

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.draft_orders import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_hook(events.DASHBOARD_CREATE, self.on_dashboard_create)
        self.register_urls(
            'plugins.installed.draft_orders.urls',
            prefix='dashboard/draft-orders/',
            namespace='draft_orders',
        )

    def on_dashboard_create(self, value, **kwargs):
        """The top bar's New menu (DASHBOARD_CREATE)."""
        value.append(
            {
                'label': 'Order',
                'url': '/dashboard/orders/new/',
                'icon': 'shopping-bag',
                'order': 10,
                'capability': 'orders.write',
                'modal': 'follow',
            }
        )
        return value

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Draft orders (by number or the customer's email) in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.draft_orders.models import DraftOrder

        return ds.add(
            value,
            DraftOrder.objects.order_by('-created_at'),
            query,
            words,
            fields=('number', 'customer_email'),
            section='Draft orders',
            kind='draft_order',
            icon='file-pen',
            capability='orders.read',
            label=lambda d: d.number,
            hint=lambda d: ' · '.join(x for x in (d.customer_email, d.status) if x),
            url=lambda d: f'/dashboard/draft-orders/{d.number}/',
        )

    def contribute_agent_tools(self) -> list:
        from plugins.installed.draft_orders.agent_tools import (
            add_draft_line_tool,
            cancel_draft_tool,
            convert_draft_tool,
            create_draft_tool,
            get_draft_tool,
            list_drafts_tool,
            remove_draft_line_tool,
            send_payment_link_tool,
            set_draft_country_tool,
        )

        return [
            list_drafts_tool,
            get_draft_tool,
            create_draft_tool,
            add_draft_line_tool,
            remove_draft_line_tool,
            cancel_draft_tool,
            convert_draft_tool,
            send_payment_link_tool,
            set_draft_country_tool,
        ]

    def contribute_dashboard_pages(self) -> list:
        # The Drafts tab of the Orders section. The shell used to hardcode
        # this link behind a template guard; contributed, it leaves with the
        # app on a disable.
        return [
            DashboardPage(
                label='Drafts',
                slug='drafts',
                view='plugins.installed.draft_orders.views.index',
                icon='file-pen',
                section='orders',
                order=20,
                url='/dashboard/draft-orders/',
            )
        ]
