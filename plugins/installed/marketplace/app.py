"""Multivendor marketplace plugin manifest."""

from __future__ import annotations

import logging

from morpheus.app import Plugin, SettingsPanel, StorefrontBlock
from morpheus.core import events

logger = logging.getLogger('morpheus.marketplace')


class MarketplacePlugin(Plugin):
    name = 'marketplace'
    label = 'Marketplace'
    version = '0.1.0'
    description = 'Multivendor marketplace: vendor onboarding, vendor orders, payouts.'
    has_models = True
    requires = ['catalog', 'orders']

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.marketplace import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        # "Edit this vendor" in the shop's staff bar.
        self.register_hook(events.STOREFRONT_STAFF_BAR, _on_staff_bar, priority=20)
        self.register_graphql_extension('plugins.installed.marketplace.graphql.queries')
        self.register_urls('plugins.installed.marketplace.urls', prefix='', namespace='marketplace')
        self.register_urls(
            'plugins.installed.marketplace.urls_dashboard',
            prefix='dashboard/marketplace/',
            namespace='marketplace_dashboard',
        )
        self.register_hook(events.ORDER_PLACED, self.on_order_placed, priority=80)
        # What each vendor is owed follows the order (balances.py).
        self.register_hook(events.ORDER_PAID, self.on_order_paid, priority=80)
        self.register_hook(events.ORDER_CANCELLED, self.on_order_changed, priority=80)
        self.register_hook(events.PAYMENT_REFUNDED, self.on_order_changed, priority=80)
        self.register_hook('return.refunded', self.on_return_refunded, priority=80)
        # An order split between vendors keeps its lines (orders/editing.py).
        self.register_hook(events.ORDER_EDIT_BLOCKERS, self.on_order_edit_blockers, priority=50)
        # Contribute the Vendor on/off panel to the dashboard customer-detail
        # page. Only registered while marketplace is enabled, so disabling the
        # plugin removes the toggle (modular-os contract).
        from plugins.installed.marketplace.customer_panel import vendor_panel  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DETAIL_PANELS, vendor_panel, priority=30)

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Vendors (by name or slug) in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.catalog.models import Vendor
        from plugins.installed.marketplace.models import VendorApplication, VendorPayout

        ds.add(
            value,
            VendorPayout.objects.select_related('vendor').order_by('-requested_at'),
            query,
            words,
            fields=('external_reference', 'vendor__name', 'notes'),
            section='Vendors',
            kind='vendor_payout',
            icon='banknote',
            capability='system.write',
            label=lambda p: f'{p.amount} to {p.vendor.name}',
            hint=lambda p: ' · '.join(x for x in ('Payout', p.status, p.external_reference) if x),
            url=lambda p: ds.one('/dashboard/apps/marketplace/payouts/', p),
        )
        ds.add(
            value,
            VendorApplication.objects.order_by('-submitted_at'),
            query,
            words,
            fields=('business_name', 'contact_email', 'tax_id'),
            text=('description',),
            section='Vendors',
            kind='vendor_application',
            icon='store',
            capability='system.write',
            label=lambda a: a.business_name,
            hint=lambda a: f'Application · {a.status}',
            url=lambda a: ds.one('/dashboard/apps/marketplace/applications/', a),
        )
        return ds.add(
            value,
            Vendor,
            query,
            words,
            fields=('name', 'slug'),
            section='Vendors',
            kind='vendor',
            icon='store',
            capability='system.write',
            label=lambda v: v.name,
            hint=lambda v: 'Vendor' if v.is_active else 'Vendor · off',
            url=lambda v: f'/dashboard/marketplace/vendors/{v.pk}/',
        )

    def contribute_storefront_blocks(self) -> list:
        # Account-page tile linking the signed-in vendor to their dashboard
        # (/vendor/me/). Renders only when the user has a Vendor row;
        # disabling the plugin removes the tile.
        return [
            StorefrontBlock(
                slot='account_nav',
                template='marketplace/blocks/account_tile.html',
                priority=30,
                context_keys=['request'],
            ),
        ]

    def on_order_edit_blockers(self, value, order=None, **kwargs):
        """ORDER_EDIT_BLOCKERS: each vendor's share was made from the lines as placed."""
        from plugins.installed.marketplace.models import VendorOrder  # noqa: PLC0415

        if order is None or not VendorOrder.objects.filter(parent_order=order).exists():
            return value
        return [
            *(value or []),
            'This order is split between vendors, so its lines stay as they are.',
        ]

    def on_order_placed(self, order, **kwargs):
        try:
            from plugins.installed.marketplace.services import split_order  # noqa: PLC0415

            split_order(order)
        except Exception as e:  # noqa: BLE001 — never block order placement
            logger.warning('marketplace: split_order failed for %s: %s', order.id, e, exc_info=True)

    def on_order_paid(self, order, **kwargs):
        # An exchange replaces goods the vendor was already credited for.
        if getattr(order, 'source', '') != 'exchange':
            self.on_order_placed(order)
        self.on_order_changed(order)

    def on_order_changed(self, order=None, **kwargs):
        if order is None:
            return
        from plugins.installed.marketplace.balances import sync_safely  # noqa: PLC0415

        sync_safely(order)

    def on_return_refunded(self, return_request=None, **kwargs):
        if return_request is not None:
            self.on_order_changed(return_request.order)

    def contribute_settings_panel(self) -> SettingsPanel:
        return SettingsPanel(
            label='Marketplace',
            description='Default commission rates and approval policy for new vendors.',
            schema=self.get_config_schema(),
            category='payments',
        )

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'default_commission_percent': {
                    'type': 'number',
                    'title': 'Default commission %',
                    'description': "Platform commission on each vendor's gross. New vendors inherit this.",
                    'default': 15,
                },
                'min_payout_threshold': {
                    'type': 'number',
                    'title': 'Minimum payout threshold',
                    'description': 'A vendor must accrue at least this much before a payout is generated.',
                    'default': 50,
                },
            },
        }

    def contribute_agent_tools(self) -> list:
        from plugins.installed.marketplace.agent_tools import (  # noqa: PLC0415
            vendors_applications_tool,
            vendors_balances_tool,
            vendors_decide_application_tool,
            vendors_list_tool,
            vendors_payouts_tool,
            vendors_recheck_balances_tool,
            vendors_set_commission_tool,
            vendors_set_payout_status_tool,
            vendors_update_tool,
        )

        return [
            vendors_list_tool,
            vendors_update_tool,
            vendors_applications_tool,
            vendors_decide_application_tool,
            vendors_set_commission_tool,
            vendors_payouts_tool,
            vendors_set_payout_status_tool,
            vendors_balances_tool,
            vendors_recheck_balances_tool,
        ]

    def contribute_dashboard_pages(self) -> list:
        from morpheus.app import DashboardPage  # noqa: PLC0415

        return [
            DashboardPage(
                label='Vendors',
                slug='vendors',
                view='plugins.installed.marketplace.dashboard.vendors_list',
                icon='store',
                section='vendors',
                order=10,
            ),
            DashboardPage(
                label='Applications',
                slug='applications',
                view='plugins.installed.marketplace.dashboard.applications_list',
                icon='inbox',
                section='vendors',
                order=15,
            ),
            DashboardPage(
                label='Vendor orders',
                slug='orders',
                view='plugins.installed.marketplace.dashboard.vendor_orders',
                icon='shopping-bag',
                section='vendors',
                order=20,
            ),
            DashboardPage(
                label='Payouts',
                slug='payouts',
                view='plugins.installed.marketplace.dashboard.payouts',
                icon='wallet',
                section='vendors',
                order=30,
            ),
            DashboardPage(
                label='Payout accounts',
                slug='payout-accounts',
                view='plugins.installed.marketplace.dashboard.payout_accounts',
                icon='credit-card',
                section='vendors',
                order=35,
            ),
            DashboardPage(
                label='Reports',
                slug='reports',
                view='plugins.installed.marketplace.dashboard.reports',
                icon='bar-chart-3',
                section='vendors',
                order=40,
            ),
        ]


def _on_staff_bar(value, obj=None, **kwargs):
    """STOREFRONT_STAFF_BAR: "Edit this vendor" for the vendor the page shows."""
    if obj is None or obj._meta.label_lower != 'catalog.vendor':
        return value
    if any(item.get('kind') == 'edit' for item in value or []):
        return value
    from django.urls import reverse

    url = reverse('marketplace_dashboard:vendor_edit', kwargs={'vendor_id': obj.pk})
    return [*(value or []), {'kind': 'edit', 'label': 'Edit this vendor', 'url': url}]
