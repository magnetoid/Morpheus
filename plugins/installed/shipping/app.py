"""Shipping plugin manifest."""

from __future__ import annotations

import logging

from core.utils.countries import is_country, normalise_country
from morpheus.app import Plugin

logger = logging.getLogger('morpheus.shipping')


def _region(address: dict | None) -> str:
    """The address's state or province, which every reader must match zones with."""
    return str((address or {}).get('region') or (address or {}).get('state') or '').strip()


class ShippingPlugin(Plugin):
    name = 'shipping'
    label = 'Shipping'
    version = '1.0.0'
    description = (
        'Shipping zones and rates (flat fee, weight or order-total tiers, free over an '
        'amount, pickup), live Shippo / EasyPost quotes, and carrier labels for parcels.'
    )
    has_models = True
    requires = ['catalog', 'orders']

    def ready(self) -> None:
        from morpheus import events  # noqa: PLC0415

        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        from plugins.installed.shipping.seo_graph import on_store_facts

        self.register_hook(events.STORE_FACTS, on_store_facts, priority=40)

        self.register_graphql_extension('plugins.installed.shipping.graphql.queries')
        # Tax must run BEFORE shipping (so shipping doesn't get taxed unless
        # we explicitly want that). Tax uses priority 20; we use 30.
        # CART_CALCULATE_TOTAL is deprecated — the canonical event is
        # CART_CALCULATE_BREAKDOWN, fired from OrderService since 2026-04.
        self.register_hook(events.CART_CALCULATE_BREAKDOWN, self.on_cart_breakdown, priority=30)
        # Checkout rate options — the storefront asks via this filter instead
        # of importing shipping.services, so rates vanish on disable.
        self.register_hook(events.CHECKOUT_SHIPPING_RATES, self.on_checkout_rates, priority=10)
        # What this store charges to ship, stated to Google by the app that
        # knows it. The SEO app used to synthesise this from config nothing
        # wrote, so every product page advertised free shipping.
        self.register_hook(events.SEO_JSONLD_GRAPH, self.on_seo_jsonld_graph, priority=50)
        # The order page's "Shipping labels" panel, while a carrier is set up.
        self.register_hook(events.ORDER_DETAIL_PANELS, self.on_order_panels, priority=30)
        self.register_hook(events.DASHBOARD_TODAY, self.on_today, priority=12)
        self.register_hook(events.DASHBOARD_SETUP_STEPS, self.on_setup_steps, priority=16)
        self.register_urls(
            'plugins.installed.shipping.urls_dashboard',
            prefix='dashboard/shipping/',
            namespace='shipping_dashboard',
        )

    def on_today(self, value, **kwargs):
        """DASHBOARD_TODAY: labels of the last two weeks the carrier never confirmed, each
        its own row, until a later label or parcel settles its order."""
        from datetime import timedelta

        from django.db.models import Exists, OuterRef
        from django.utils import timezone

        from core.today import item
        from plugins.installed.orders.models import Fulfillment
        from plugins.installed.shipping.models import ShippingLabel

        later = {'order': OuterRef('order'), 'created_at__gt': OuterRef('created_at')}
        labels = (
            ShippingLabel.objects.filter(
                status='unconfirmed', created_at__gte=timezone.now() - timedelta(days=14)
            )
            .exclude(Exists(ShippingLabel.objects.filter(status='bought', **later)))
            .exclude(Exists(Fulfillment.objects.filter(**later)))
            .select_related('order')
        )
        for label in labels.order_by('-created_at'):
            number = label.order.order_number
            value.append(
                item(
                    f'shipping.label.{label.pk}',
                    f'shipping label to check, order #{number}',
                    1,
                    f'/dashboard/orders/{number}/',
                    capability='orders.read',
                    tone='danger',
                    hint=f'{label.get_provider_display()} may have charged you for it.',
                    icon='truck',
                )
            )
        return value

    def on_setup_steps(self, value, **kwargs):
        """DASHBOARD_SETUP_STEPS: what delivery costs, on a store with goods to send."""
        from django.apps import apps

        from plugins.installed.shipping.models import ShippingRate

        product = apps.get_model('catalog', 'Product')
        if product.objects.shoppable().filter(requires_shipping=True).exists():
            value.append(
                {
                    'key': 'shipping',
                    'label': 'Set your delivery prices',
                    'hint': 'Until there is one, checkout charges nothing for delivery.',
                    'url': '/dashboard/shipping/zones/',
                    'done': ShippingRate.objects.filter(is_active=True).exists(),
                }
            )
        return value

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Shipping zones and rates (by name) in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.shipping.models import ShippingRate, ShippingZone

        page = '/dashboard/shipping/zones/'
        ds.add(
            value,
            ShippingZone,
            query,
            words,
            fields=('name',),
            section='Shipping',
            kind='shipping_zone',
            icon='map',
            capability='shipping.write',
            label=lambda z: z.name,
            hint=lambda z: 'Shipping zone',
            url=lambda z: f'{page}?edit_kind=zone&edit={z.pk}',
        )
        return ds.add(
            value,
            ShippingRate.objects.select_related('zone'),
            query,
            words,
            fields=('name', 'description'),
            section='Shipping',
            kind='shipping_rate',
            icon='truck',
            capability='shipping.write',
            label=lambda r: r.name,
            hint=lambda r: f'Shipping rate · {r.zone.name}',
            url=lambda r: f'{page}?edit_kind=rate&edit={r.pk}',
        )

    def get_config_schema(self):
        return {
            'type': 'object',
            'properties': {
                'show_delivery_estimate': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Show delivery estimate at checkout',
                    'description': (
                        'Under each shipping choice at checkout, show how many business '
                        "days delivery takes: the handling time plus the rate's fastest "
                        'and slowest delivery days. The order page and the order email '
                        'repeat the estimate the shopper chose. Rates without delivery '
                        'days show nothing.'
                    ),
                },
                **{
                    f'default_parcel_{side}': {
                        'type': 'string',
                        'default': '',
                        'title': f'Usual box: {side} (cm)',
                        'description': (
                            'The box carriers are told about for products without a size of '
                            'their own. All three sides are needed.'
                        ),
                    }
                    for side in ('length', 'width', 'height')
                },
                'customs_signer': {
                    'type': 'string',
                    'default': '',
                    'title': 'Who signs customs declarations',
                    'description': (
                        'The person who certifies what a label declares. A label for a '
                        'parcel that crosses a customs border needs it.'
                    ),
                    'maxLength': 100,
                    # It signs a legal statement: the merchant's own to give.
                    'x-agent-writable': False,
                },
                'customs_default_origin': {
                    'type': 'string',
                    'default': '',
                    'title': 'Default country of origin',
                    'description': (
                        'A two-letter country code for products that name none of their own.'
                    ),
                    'maxLength': 2,
                },
                'customs_default_hs_code': {
                    'type': 'string',
                    'default': '',
                    'title': 'Default HS code',
                    'description': (
                        'For products that name none of their own; 4901.99 is printed books.'
                    ),
                    'maxLength': 20,
                },
                'import_charges_notice': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Say at checkout that import charges may be due',
                    'description': (
                        'Shown with the shipping choices when the order crosses a customs border.'
                    ),
                },
                'import_charges_text': {
                    'type': 'string',
                    'default': '',
                    'title': 'What the import-charges notice says',
                    'description': 'Blank uses the standard wording.',
                    'maxLength': 400,
                },
            },
        }

    def on_checkout_rates(self, value, cart=None, address=None, for_order=False, **kwargs):
        """CHECKOUT_SHIPPING_RATES: normalized rate options for checkout.

        Returns [{'id','label','amount','currency'}], or None when no zone
        matches — leaving the filter value untouched so checkout falls back
        to free standard delivery (the behaviour stores without configured
        zones already rely on). [] when the zone's live rate has no price now:
        None would make that delivery free. ``for_order``: the order is being placed, so an
        address whose country cannot be read is [] too, where the store has rates. Raising is fine — the bus isolates it.
        """
        from plugins.installed.shipping.services import (  # noqa: PLC0415
            has_live_rate,
            has_rates,
            list_available_rates,
        )

        address = address or {}
        country, region = (address.get('country') or '').strip(), _region(address)
        rates = list_available_rates(cart=cart, country=country, region=region, address=address)
        from plugins.installed.shipping.seo_graph import (  # noqa: PLC0415
            delivery_estimate,
            estimate_shown,
        )

        shown = estimate_shown()
        normalized = []
        for r in rates or []:
            option = {
                'id': r['rate_id'],
                'label': r['name'],
                'amount': r['amount'].amount,
                'currency': str(r['amount'].currency),
            }
            estimate = (
                delivery_estimate(r.get('estimated_days_min'), r.get('estimated_days_max'))
                if shown
                else None
            )
            if estimate:
                option['estimate'] = estimate
            normalized.append(option)
        if not normalized and has_live_rate(country, region):
            return []
        if (
            not normalized
            and for_order
            and not is_country(normalise_country(country))
            and has_rates()
        ):
            return []
        return normalized or None

    def on_seo_jsonld_graph(self, value, page=None, request=None, **kwargs):
        from plugins.installed.shipping.seo_graph import on_seo_jsonld_graph  # noqa: PLC0415

        return on_seo_jsonld_graph(value, page=page, request=request, **kwargs)

    def on_order_panels(self, value, order=None, request=None, **kwargs):
        from plugins.installed.shipping.order_panel import (  # noqa: PLC0415
            customs_panel,
            order_panel,
        )

        value = order_panel(value, order=order, request=request, **kwargs)
        return customs_panel(value, order=order, request=request, **kwargs)

    def on_cart_breakdown(self, value, cart=None, address=None, shipping_rate_id=None, **kwargs):
        if cart is None or not isinstance(value, dict):
            return value
        if not shipping_rate_id:
            return value
        try:
            meta = value.get('meta') or {}
            # Until the choice is priced below; an order is not placed on one that is not.
            meta['shipping_unpriced'] = True
            value['meta'] = meta
            free_shipping = bool(meta.get('free_shipping'))

            from plugins.installed.shipping.services import quote_rate  # noqa: PLC0415

            country = (address or {}).get('country', '')
            region = _region(address)
            quote = quote_rate(
                cart=cart,
                rate_id=shipping_rate_id,
                country=country,
                region=region,
                address=address,
            )
            if not quote:
                return value

            from plugins.installed.shipping.seo_graph import (  # noqa: PLC0415
                delivery_estimate,
                estimate_shown,
            )

            # The promise the shopper saw, kept on the order (Order.delivery_estimate).
            estimate = (
                delivery_estimate(quote.get('estimated_days_min'), quote.get('estimated_days_max'))
                if estimate_shown()
                else None
            )
            if estimate:
                meta['delivery_estimate'] = estimate
                value['meta'] = meta

            amount = quote.get('amount')
            if free_shipping:
                from decimal import Decimal  # noqa: PLC0415

                from djmoney.money import Money  # noqa: PLC0415

                currency = str(
                    value.get('currency') or getattr(value.get('subtotal'), 'currency', 'USD')
                )
                amount = Money(Decimal('0'), currency)

            if amount is not None:
                value['shipping'] = amount
                meta.pop('shipping_unpriced', None)
                meta['shipping_rate_name'] = quote.get('name') or ''
                value['meta'] = meta

            subtotal = value.get('subtotal')
            shipping = value.get('shipping')
            tax = value.get('tax')
            discount = value.get('discount')
            currency = str(value.get('currency') or getattr(subtotal, 'currency', 'USD'))
            from decimal import Decimal  # noqa: PLC0415

            from djmoney.money import Money  # noqa: PLC0415

            subtotal_a = Decimal(str(getattr(subtotal, 'amount', 0) or 0))
            shipping_a = Decimal(str(getattr(shipping, 'amount', 0) or 0))
            tax_a = Decimal(str(getattr(tax, 'amount', 0) or 0))
            discount_a = Decimal(str(getattr(discount, 'amount', 0) or 0))
            total_a = subtotal_a + shipping_a + tax_a - discount_a
            if total_a < 0:
                total_a = Decimal('0')
            value['total'] = Money(total_a.quantize(Decimal('0.01')), currency)

            return value
        except Exception as e:  # noqa: BLE001
            logger.warning('shipping: on_cart_breakdown failed: %s', e, exc_info=True)
            return value

    def on_cart_total(self, value, cart=None, address=None, shipping_rate_id=None, **kwargs):
        """Add the chosen shipping rate's amount to the cart total."""
        if cart is None or not shipping_rate_id:
            return value
        try:
            from plugins.installed.shipping.services import quote_rate  # noqa: PLC0415

            country = (address or {}).get('country', '')
            region = _region(address)
            quote = quote_rate(
                cart=cart,
                rate_id=shipping_rate_id,
                country=country,
                region=region,
                address=address,
            )
            if quote and quote['amount']:
                return value + quote['amount']
            return value
        except Exception as e:  # noqa: BLE001
            logger.warning('shipping: on_cart_total failed: %s', e, exc_info=True)
            return value

    def contribute_agent_tools(self) -> list:
        from plugins.installed.shipping.agent_tools import (  # noqa: PLC0415
            add_flat_rate_tool,
            buy_label_tool,
            customs_details_tool,
            list_zones_tool,
            set_rate_tool,
        )

        return [
            list_zones_tool,
            add_flat_rate_tool,
            set_rate_tool,
            buy_label_tool,
            customs_details_tool,
        ]

    def contribute_storefront_blocks(self) -> list:
        # "Add X for free shipping" progress bar in the cart summary. Self-hides
        # when no free_over rate is configured. Attacks the top cart-abandonment
        # driver (unexpected shipping cost) and nudges AOV toward the threshold.
        from morpheus import StorefrontBlock  # noqa: PLC0415

        return [
            StorefrontBlock(
                slot='cart_summary_extra',
                template='shipping/blocks/free_progress.html',
                priority=20,
            ),
            # The shipping page's prices: the configured rates, never theme copy.
            StorefrontBlock(
                slot='shipping_rates',
                template='shipping/blocks/rates.html',
                priority=10,
            ),
            # Import charges may be due, under the shipping choices (off by default).
            StorefrontBlock(
                slot='checkout_rates_extra',
                template='shipping/blocks/import_charges.html',
                priority=10,
            ),
        ]

    def contribute_dashboard_pages(self) -> list:
        from morpheus import DashboardPage  # noqa: PLC0415

        # Zones + rates are one tabbed "Shipping" area now (the page templates
        # carry the Zones | Rates tab bar), so the settings nav shows a single
        # "Shipping" entry instead of two. Both views/URLs stay intact.
        return [
            DashboardPage(
                label='Shipping zones',
                slug='zones',
                view='plugins.installed.shipping.dashboard.zones',
                icon='truck',
                section='shipping',
                order=10,
                nav='settings',
                url='/dashboard/shipping/zones/',
                hint='Zones, rates and free-shipping rules',
            ),
        ]

    # No SettingsPanel: carrier credentials (Shippo / EasyPost keys + origin)
    # and the tax-on-shipping flag are edited in the "Carriers & options"
    # section of the unified Shipping page (dashboard.zones), which writes them
    # to PluginConfig.config — the same dict services.quote_rate reads. The old
    # panel was a duplicate "Shipping" settings entry alongside the merged page;
    # removed per ADR 0003 (one settings surface per domain, in the owning app).
