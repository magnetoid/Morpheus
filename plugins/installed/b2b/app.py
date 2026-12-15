"""B2B plugin manifest."""

from __future__ import annotations

from morpheus.app import DashboardPage, Plugin, SettingsPanel
from morpheus.core import events


class B2bPlugin(Plugin):
    name = 'b2b'
    label = 'B2B'
    version = '1.0.0'
    description = (
        'B2B commerce: quotes, per-account price lists, net-N payment terms. '
        'Reuses crm.Account; adds Quote/QuoteLine + PriceList + '
        'NetTermsAgreement models.'
    )
    has_models = True
    requires = ['catalog', 'orders', 'crm']
    #: Every web worker follows the price-list switch within this many seconds.
    config_fresh_s = 10

    def ready(self) -> None:
        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        # After the merchant's own price rules (50): what was agreed is the last word.
        self.register_hook(events.PRODUCT_CALCULATE_PRICE, self.on_calculate_price, priority=90)
        self.register_urls(
            'plugins.installed.b2b.urls_dashboard',
            prefix='dashboard/b2b/',
            namespace='b2b_dashboard',
        )
        # Storefront-facing routes (bulk CSV reorder uploader).
        self.register_urls(
            'plugins.installed.b2b.urls',
            prefix='b2b/',
            namespace='b2b',
        )

    def on_calculate_price(self, value, product=None, customer=None, variant=None, **kwargs):
        """A signed-in customer's company price, where a price list names one."""
        if customer is None:
            return value
        from plugins.installed.b2b import pricing

        mode = self.get_config_value('price_lists', 'off')
        return pricing.apply(value, product=product, customer=customer, variant=variant, mode=mode)

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Price lists (by name) in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.b2b.models import PriceList

        return ds.add(
            value,
            PriceList,
            query,
            words,
            fields=('name', 'description'),
            section='Price lists',
            kind='price_list',
            icon='tags',
            capability='b2b.write',
            label=lambda p: p.name,
            hint=lambda p: 'Price list',
            url=lambda p: f'/dashboard/b2b/pricelists/{p.pk}/',
        )

    def contribute_agent_tools(self) -> list:
        from plugins.installed.b2b.agent_tools import (  # noqa: PLC0415
            list_quotes_tool,
            price_lists_tool,
            set_company_tool,
            set_net_terms_tool,
            set_price_tool,
        )

        return [
            list_quotes_tool,
            set_net_terms_tool,
            price_lists_tool,
            set_price_tool,
            set_company_tool,
        ]

    def contribute_settings_panel(self) -> SettingsPanel:
        return SettingsPanel(
            label='B2B',
            description='What a company with a price list pays.',
            schema=self.get_config_schema(),
            category='products',
        )

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'price_lists': {
                    'type': 'string',
                    'title': 'Price lists in the shop',
                    'description': (
                        'off: price lists change nothing. lowest: a company pays its list '
                        'price when it is below the shop price. agreed: a company always '
                        'pays its list price, even when the shop price is lower.'
                    ),
                    'enum': ['off', 'lowest', 'agreed'],
                    'default': 'off',
                },
            },
        }

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Price lists',
                slug='pricelists',
                view='plugins.installed.b2b.dashboard.pricelists',
                icon='tag',
                section='products',
                order=70,
            ),
        ]
