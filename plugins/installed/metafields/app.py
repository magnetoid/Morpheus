"""metafields plugin manifest."""

from __future__ import annotations

import logging

from morpheus.app import DashboardPage, Plugin
from morpheus.core import MorpheusEvents

logger = logging.getLogger('morpheus.metafields')


class MetafieldsPlugin(Plugin):
    name = 'metafields'
    label = 'Metafields'
    version = '0.1.0'
    description = (
        'Schema-less custom fields on any record — products, customers, '
        'orders, pages, anything. Same idea as Shopify metafields but '
        "works on every Morpheus model out of the box via Django's "
        'GenericForeignKey.'
    )
    has_models = True

    def ready(self) -> None:
        self.register_hook(MorpheusEvents.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_urls(
            'plugins.installed.metafields.urls',
            prefix='dashboard/metafields/',
            namespace='metafields',
        )

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Custom fields (by name or what they hold) in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.metafields.models import Metafield

        ds.create(
            value,
            words,
            'New custom field',
            '/dashboard/metafields/new/',
            capability='system.write',
        )
        return ds.add(
            value,
            Metafield.objects.select_related('content_type'),
            query,
            words,
            fields=('namespace', 'key', 'description'),
            text=('value',),
            section='Custom fields',
            kind='metafield',
            icon='braces',
            capability='system.write',
            label=lambda m: f'{m.namespace}.{m.key}',
            hint=lambda m: f'Custom field on a {m.content_type.name}',
            url=lambda m: f'/dashboard/metafields/{m.pk}/edit/',
        )

    def contribute_agent_tools(self) -> list:
        from plugins.installed.metafields.agent_tools import (  # noqa: PLC0415
            metafields_delete_tool,
            metafields_list_for_tool,
            metafields_set_tool,
        )

        return [metafields_list_for_tool, metafields_set_tool, metafields_delete_tool]

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                slug='index',
                label='Metafields',
                section='developer',
                icon='braces',
                view='plugins.installed.metafields.views.index',
                order=30,
                nav='settings',
                hint='Custom fields on products, customers and orders',
            ),
        ]
