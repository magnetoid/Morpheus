"""Quote requests app manifest (v0.228.0)."""

from __future__ import annotations

from morpheus.app import DashboardPage, Plugin, SettingsPanel, StorefrontBlock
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
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.quote_requests import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

        self.register_hook(events.PRODUCT_SOLD_BY_QUOTE, self.on_sold_by_quote)
        self.register_hook(events.PRODUCTS_SOLD_BY_QUOTE, self.on_all_sold_by_quote)
        self.register_hook(events.QUOTE_PRICES_SHOWN, self.on_prices_shown)
        self.register_urls(
            'plugins.installed.quote_requests.urls',
            prefix='quote-request/',
            namespace='quote_requests',
            surface='storefront',
        )
        self.register_urls(
            'plugins.installed.quote_requests.urls_dashboard',
            prefix='dashboard/quote-requests/',
            namespace='quote_requests_dashboard',
        )
        self.register_hook(events.PRODUCT_FORM_CARDS, self.on_product_form_cards, priority=72)
        self.register_hook(events.PRODUCT_FORM_SAVED, self.on_product_form_saved, priority=72)
        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        from plugins.installed.quote_requests.dashboard import on_today  # noqa: PLC0415

        self.register_hook(events.DASHBOARD_TODAY, on_today, priority=20)

    def on_sold_by_quote(self, value, product_id='', **kwargs):
        from plugins.installed.quote_requests.selling import sold_by_quote

        return value or sold_by_quote(product_id)

    def on_all_sold_by_quote(self, value, **kwargs):
        from plugins.installed.quote_requests.selling import all_sold_by_quote

        return all_sold_by_quote()

    def on_prices_shown(self, value, **kwargs):
        return value or bool(self.get_config_value('show_prices', False))

    def on_product_form_cards(self, value, product=None, **kwargs):
        if product is None or not getattr(product, 'pk', None):
            return value
        if getattr(product, 'product_type', '') == 'service':
            return value
        from plugins.installed.quote_requests.models import QuoteProduct
        from plugins.installed.quote_requests.selling import _mode

        value.append(
            {
                'template': 'quote_requests/_product_form_card.html',
                'context': {
                    'quote_marked': QuoteProduct.objects.filter(product=product).exists(),
                    'quote_all': _mode() == 'all',
                },
                'order': 72,
            }
        )
        return value

    def on_product_form_saved(self, product=None, post=None, **kwargs):
        if product is None or post is None or not post.get('quote_card'):
            return  # the card was not on this form
        from plugins.installed.quote_requests.selling import mark

        mark(product, bool(post.get('sold_by_quote')))

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        from plugins import dashboard_search as ds
        from plugins.installed.quote_requests.models import QuoteRequest

        ds.add(
            value,
            QuoteRequest.objects.select_related('product'),
            query,
            words,
            fields=('name', 'email', 'phone', 'product__name'),
            text=('message',),
            section='Quote requests',
            kind='quote_request',
            icon='message-square',
            capability='b2b.read',
            label=lambda r: r.name,
            hint=lambda r: f'Quote request · {r.product or ""} · {r.email}',
            url=lambda r: f'/dashboard/quote-requests/{r.pk}/',
        )
        return value

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Quote requests',
                slug='requests',
                view='plugins.installed.quote_requests.dashboard.requests',
                icon='message-square',
                section='orders',
                order=24,
            ),
        ]

    def contribute_agent_tools(self) -> list:
        from plugins.installed.quote_requests.agent_tools import close_tool, list_tool, mark_tool

        return [list_tool, close_tool, mark_tool]

    def contribute_storefront_blocks(self) -> list:
        # The form under the price; it renders only for a product sold by quote.
        return [
            StorefrontBlock(
                slot='pdp_below_price',
                template='quote_requests/blocks/pdp_form.html',
                priority=10,
                context_keys=['product', 'request'],
            ),
            # In dialog mode: the one dialog every "Request a quote" link opens.
            StorefrontBlock(
                slot='global_below_body',
                template='quote_requests/blocks/dialog.html',
                priority=60,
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
                        'all: every product but bookable services. none: no product; each '
                        'one shows its price and the cart button, and the marks are kept.'
                    ),
                    'enum': ['marked', 'all', 'none'],
                    'default': 'marked',
                },
                'show_prices': {
                    'type': 'boolean',
                    'title': 'Show a guide price',
                    'description': (
                        'Shows the price you keep on a product sold by quote as "Guide price", '
                        'with the quote form. It still cannot be bought from the cart. Off: '
                        '"Price on request".'
                    ),
                    'default': False,
                },
                'form_display': {
                    'type': 'string',
                    'title': 'Where the quote form is',
                    'description': (
                        'theme: as the theme shows it. inline: under the price. dialog: a '
                        'button under the price, and a dialog any "Request a quote" link opens.'
                    ),
                    'enum': ['theme', 'inline', 'dialog'],
                    'default': 'theme',
                },
            },
        }
