"""Quote requests app manifest (v0.228.0)."""

from __future__ import annotations

from morpheus.app import Plugin, SettingsPanel
from morpheus.core import events


class QuoteRequestsPlugin(Plugin):
    name = 'quote_requests'
    label = 'Quote requests'
    version = '1.0.0'
    description = (
        'Products sold by quote: no price or cart button, and a form that turns a '
        "visitor's request into a draft quote."
    )
    has_models = True
    requires = ['catalog', 'orders', 'crm', 'b2b']
    #: Every worker follows the app's switches within this many seconds.
    config_fresh_s = 10

    def ready(self) -> None:
        self.register_hook(events.PRODUCT_SOLD_BY_QUOTE, self.on_sold_by_quote)
        self.register_hook(events.PRODUCTS_SOLD_BY_QUOTE, self.on_all_sold_by_quote)

    def on_sold_by_quote(self, value, product_id='', **kwargs):
        from plugins.installed.quote_requests.selling import sold_by_quote

        return value or sold_by_quote(product_id)

    def on_all_sold_by_quote(self, value, **kwargs):
        from plugins.installed.quote_requests.selling import all_sold_by_quote

        return all_sold_by_quote()

    def contribute_settings_panel(self) -> SettingsPanel:
        return SettingsPanel(
            label='Quote requests',
            description='Products sold by quote, and the form that asks for one.',
            schema=self.get_config_schema(),
            category='products',
        )

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'sell_by_quote': {
                    'type': 'string',
                    'title': 'Products sold by quote',
                    'description': (
                        'marked: only the products you mark "Sold by quote" on their page. '
                        'all: every product but bookable services.'
                    ),
                    'enum': ['marked', 'all'],
                    'default': 'marked',
                },
            },
        }
