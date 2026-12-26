"""B2B plugin manifest."""

from __future__ import annotations

from morpheus.app import DashboardPage, Plugin, SettingsPanel
from morpheus.core import events


class B2bPlugin(Plugin):
    name = 'b2b'
    label = 'B2B'
    version = '1.0.0'
    description = (
        'B2B commerce: quotes a customer accepts as an order, price lists per company '
        'and payment terms with a credit limit.'
    )
    has_models = True
    requires = ['catalog', 'orders', 'crm', 'payments']
    #: Every worker follows the app's switches within this many seconds.
    config_fresh_s = 10

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.b2b import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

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
        # A quote's public page (the link staff email).
        self.register_urls(
            'plugins.installed.b2b.urls_quotes',
            prefix='quotes/',
            namespace='b2b_quotes',
            surface='storefront',
        )
        from plugins.installed.b2b.net_terms import NetTermsGateway
        from plugins.installed.payments.gateway import gateway_registry

        # It answers "not set up" while this app or its payment terms are off.
        gateway_registry.register(NetTermsGateway())
        self.register_hook(events.OFFLINE_GATEWAYS, self.on_offline_gateways)
        self.register_hook(events.ORDER_EDIT_BLOCKERS, self.on_order_edit_blockers, priority=50)
        self.register_hook(events.ORDER_DETAIL_PANELS, self.on_order_panels, priority=20)

    def on_calculate_price(self, value, product=None, customer=None, variant=None, **kwargs):
        """A signed-in customer's company price, where a price list names one."""
        if customer is None:
            return value
        from plugins.installed.b2b import pricing

        mode = self.get_config_value('price_lists', 'off')
        return pricing.apply(value, product=product, customer=customer, variant=variant, mode=mode)

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Quotes, companies and price lists in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.b2b.models import PriceList, Quote
        from plugins.installed.crm.models import Account

        ds.create(
            value, words, 'New quote', '/dashboard/apps/b2b/quotes/?add=1', capability='b2b.write'
        )
        ds.create(
            value,
            words,
            'New company',
            '/dashboard/apps/b2b/companies/?add=1',
            capability='b2b.write',
        )
        ds.add(
            value,
            Quote.objects.select_related('account'),
            query,
            words,
            fields=('quote_number', 'contact_email', 'account__name'),
            text=('note_to_customer', 'internal_note'),
            section='Quotes',
            kind='quote',
            icon='file-text',
            capability='b2b.write',
            label=lambda q: q.quote_number,
            hint=lambda q: f'Quote · {q.account or q.contact_email} · {q.total}',
            url=lambda q: f'/dashboard/b2b/quotes/{q.pk}/',
        )
        ds.add(
            value,
            Account,
            query,
            words,
            fields=('name', 'domain'),
            section='Companies',
            kind='company',
            icon='building-2',
            capability='b2b.write',
            label=lambda a: a.name,
            hint=lambda a: 'Company',
            url=lambda a: f'/dashboard/b2b/companies/{a.pk}/',
        )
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

    def on_offline_gateways(self, value, **kwargs):
        """OFFLINE_GATEWAYS: an order on a company's account is paid later by design."""
        from plugins.installed.b2b.net_terms import SLUG

        return [*(value or []), SLUG]

    def on_order_edit_blockers(self, value, order=None, **kwargs):
        """ORDER_EDIT_BLOCKERS: the credit limit was checked for the total as placed."""
        from plugins.installed.b2b import net_terms

        if order is None or net_terms.due_date(order) is None:
            return value
        return [
            *(value or []),
            'This order is on a company account, checked against its credit limit as it was '
            'placed, so its lines stay as they are. Cancel it and place it again.',
        ]

    def on_order_panels(self, value, order=None, request=None, **kwargs):
        """The order page's "Payment terms" panel, for an order on a company's account."""
        from plugins.installed.b2b import net_terms

        due = net_terms.due_date(order) if order is not None else None
        if due is None or not isinstance(value, list):
            return value
        from django.template.loader import render_to_string
        from django.utils import timezone

        open_ = order.payment_status not in (
            'paid',
            'partially_refunded',
            'refunded',
        ) and order.status not in ('cancelled', 'refunded')
        html = render_to_string(
            'b2b/dashboard/order_terms_panel.html',
            {
                'terms': order.metadata[net_terms.KEY],
                'due': due,
                'open': open_,
                'overdue': open_ and due < timezone.localdate(),
            },
            request=request,
        )
        value.append({'label': 'Payment terms', 'html': html, 'priority': 20})
        return value

    def contribute_email_templates(self) -> list:
        from morpheus.app import EmailTemplateDef

        return [
            EmailTemplateDef(
                key='b2b_quote',
                label='Quote',
                default_subject='Your quote {{ quote.quote_number }}',
                group='Orders',
                description='Sent when staff send a customer a quote, with the link to accept it.',
            ),
            EmailTemplateDef(
                key='b2b_on_account',
                label='Order on a company account',
                default_subject='Order #{{ order.order_number }} is on your company account',
                group='Orders',
                description='Sent when a company buyer chooses to pay later, with the due date.',
            ),
        ]

    def contribute_agent_tools(self) -> list:
        from plugins.installed.b2b.agent_tools import (  # noqa: PLC0415
            companies_tool,
            list_quotes_tool,
            price_lists_tool,
            save_quote_tool,
            send_quote_tool,
            set_company_tool,
            set_net_terms_tool,
            set_price_tool,
        )

        return [
            companies_tool,
            list_quotes_tool,
            save_quote_tool,
            send_quote_tool,
            set_net_terms_tool,
            price_lists_tool,
            set_price_tool,
            set_company_tool,
        ]

    def contribute_settings_panel(self) -> SettingsPanel:
        return SettingsPanel(
            label='B2B',
            description='Company prices, quotes and paying later.',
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
                'quotes_enabled': {
                    'type': 'boolean',
                    'title': 'Send quotes',
                    'description': 'Email a customer a quote they can accept as an order. '
                    'Off: none can be sent, and links already sent stop working.',
                    'default': False,
                },
                'quote_valid_days': {
                    'type': 'integer',
                    'title': 'Days a quote stays open',
                    'description': 'For a quote you send without a last day.',
                    'minimum': 1,
                    'maximum': 365,
                    'default': 30,
                },
                'net_terms_enabled': {
                    'type': 'boolean',
                    'title': 'Let approved companies pay later',
                    'description': 'Offers the buyers of a company with payment terms a way to '
                    'order now and pay by a due date, within its credit limit.',
                    'default': False,
                },
            },
        }

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Quotes',
                slug='quotes',
                view='plugins.installed.b2b.dashboard_quotes.quotes',
                icon='file-text',
                section='orders',
                order=25,
            ),
            DashboardPage(
                label='Companies',
                slug='companies',
                view='plugins.installed.b2b.dashboard_companies.companies',
                icon='building-2',
                section='customers',
                order=60,
            ),
            DashboardPage(
                label='Price lists',
                slug='pricelists',
                view='plugins.installed.b2b.dashboard.pricelists',
                icon='tag',
                section='products',
                order=70,
            ),
        ]
