"""Quote requests app manifest (v0.228.0)."""

from __future__ import annotations

from morpheus.app import Plugin, SettingsPanel, StorefrontBlock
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
        self.register_urls(
            'plugins.installed.quote_requests.urls',
            prefix='quote-request/',
            namespace='quote_requests',
            surface='storefront',
        )

    def on_sold_by_quote(self, value, product_id='', **kwargs):
        from plugins.installed.quote_requests.selling import sold_by_quote

        return value or sold_by_quote(product_id)

    def on_all_sold_by_quote(self, value, **kwargs):
        from plugins.installed.quote_requests.selling import all_sold_by_quote

        return all_sold_by_quote()

    def contribute_storefront_blocks(self) -> list:
        # The form under the price; it renders only for a product sold by quote.
        return [
            StorefrontBlock(
                slot='pdp_below_price',
                template='quote_requests/blocks/pdp_form.html',
                priority=10,
                context_keys=['product', 'request'],
            ),
        ]

    def contribute_email_templates(self) -> list:
        from morpheus.app import EmailTemplateDef

        return [
            EmailTemplateDef(
                key='quote_request_staff',
                label='Quote request (to the store)',
                default_subject='Quote request: {{ product.name }}',
                group='Orders',
                description='Sent to the store when a visitor asks for a quote.',
            ),
            EmailTemplateDef(
                key='quote_request_received',
                label='Quote request received',
                default_subject='We have your request',
                group='Orders',
                description='Sent to a visitor who asked for a quote.',
            ),
        ]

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
