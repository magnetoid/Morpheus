"""Booking marketplace plugin manifest.

Multivendor *services* marketplace: vendors offer time-slot BookableServices,
customers book a slot. Reuses catalog.Vendor (a vendor can sell products via the
`marketplace` plugin AND offer bookable services here — different concept, same
owner). Ships DISABLED by default (enabled_by_default = False): the storefront
/bookings/ surface and the dashboard page appear only after the merchant turns
it on in Dashboard → Apps.
"""

from __future__ import annotations

from morpheus.app import DashboardPage, Plugin
from morpheus.core import events


class BookingMarketplacePlugin(Plugin):
    name = 'booking_marketplace'
    label = 'Booking marketplace'
    version = '1.0.0'
    description = (
        'Montenegro experience engine — bookable experiences and stays from '
        'local hosts, plus the editorial layer around them: destination guides '
        '(/places/), hotels (/hotels/) and the events calendar (/events/). '
        'Off by default; enable from Dashboard → Apps.'
    )
    has_models = True
    # cms + seo are real deps, not surfaces: the Montenegro seeders write
    # cms Pages (journal, guides) and seo Redirects/SiteSeoSettings, and the
    # sitemap/AI-feed contributions are asserted against seo's renderers.
    requires = ['catalog', 'cms', 'seo']
    enabled_by_default = False

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.booking_marketplace import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)
        self.register_hook(events.CUSTOMER_ERASURE_BLOCKERS, gdpr.on_erasure_blockers, priority=50)
        from plugins.installed.booking_marketplace.dashboard import on_today  # noqa: PLC0415

        self.register_hook(events.DASHBOARD_TODAY, on_today, priority=15)

        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_hook(events.DASHBOARD_CREATE, self.on_dashboard_create)
        # "Edit this listing" in the shop's staff bar.
        self.register_hook(events.STOREFRONT_STAFF_BAR, _on_staff_bar, priority=20)
        # Storefront /bookings/ surface — only wired while the plugin is enabled.
        self.register_urls(
            'plugins.installed.booking_marketplace.urls',
            prefix='',
            namespace='booking_marketplace',
        )
        # The dashboard's listing editor; the list is the Listings DashboardPage.
        self.register_urls(
            'plugins.installed.booking_marketplace.urls_dashboard',
            prefix='dashboard/listings/',
            namespace='booking_marketplace_dash',
        )
        # Header megamenu data (categories, destinations, place columns).
        # This context processor was written but never registered, so every
        # theme reading `nav_categories` / `nav_destinations` / `storefront_nav`
        # from this plugin got VariableDoesNotExist — a live 500 — instead of a
        # menu. Passed as the callable, matching orders/brand_kit/feature_adoption.
        from plugins.installed.booking_marketplace.context_processors import (  # noqa: PLC0415
            storefront_nav,
        )

        self.register_context_processor(storefront_nav)
        # Fold experiences/places/stays into seo's sitemap without seo ever
        # importing this plugin — the hook bus skips this handler for free
        # while booking_marketplace is disabled (ADR 0023).
        from plugins.installed.booking_marketplace.sitemap import contribute_sitemap_urls

        self.register_hook(events.SITEMAP_URLS, contribute_sitemap_urls, priority=50)

        # A listing extends a catalog Product (docs/plans/booking-extends-product-2026-10.md):
        # an edit in the product editor reaches the booking page.
        from plugins.installed.booking_marketplace.products import on_product_updated

        self.register_hook(events.PRODUCT_UPDATED, on_product_updated, priority=50)
        # Its booking fields on the product editor (disappears with the app, ADR 0023).
        from plugins.installed.booking_marketplace.product_card import (
            on_product_form_cards,
            on_product_form_saved,
        )

        self.register_hook(events.PRODUCT_FORM_CARDS, on_product_form_cards, priority=60)
        self.register_hook(events.PRODUCT_FORM_SAVED, on_product_form_saved, priority=60)

        # Same arrangement for /ai/products.json: this store's inventory is
        # not a catalog Product, so without this the AI shopping feed reports
        # an empty shop to every crawler.
        from plugins.installed.booking_marketplace.ai_feed import contribute_ai_feed_items

        self.register_hook(events.AI_FEED_ITEMS, contribute_ai_feed_items, priority=50)
        self.register_hook(events.HEALTH_CHECKS, self.on_health_checks, priority=45)

        # And for /llms.txt, which had the same blind spot: seo enumerates
        # catalog.Product only, so the file advertised an empty catalogue.
        from plugins.installed.booking_marketplace.llms import contribute_llms_sections

        self.register_hook(events.SEO_LLMS_SECTIONS, contribute_llms_sections, priority=50)

        # What each route is, the entity nodes for its one JSON-LD graph, what a
        # host's page lists, and where a search lands — all answered here so
        # neither seo nor the storefront shell imports this vertical
        # (`booking_marketplace/seo.py` explains each).
        from plugins.installed.booking_marketplace import seo as booking_seo

        self.register_hook(events.SEO_RESOLVE_PAGE, booking_seo.on_seo_resolve_page, priority=40)
        self.register_hook(events.SEO_JSONLD_GRAPH, booking_seo.on_seo_jsonld_graph, priority=50)
        self.register_hook(
            events.VENDOR_LISTING_COUNTS, booking_seo.on_vendor_listing_counts, priority=50
        )
        self.register_hook(
            events.STOREFRONT_VENDOR_SECTIONS, booking_seo.on_vendor_sections, priority=50
        )
        self.register_hook(events.STOREFRONT_SEARCH_PATH, booking_seo.on_search_path, priority=50)
        # Places, hotels and events, for the store's other languages (core.i18n).
        from plugins.installed.booking_marketplace.translations import on_translatable_content

        self.register_hook(events.TRANSLATABLE_CONTENT, on_translatable_content, priority=20)
        # The Funnel page's `bookings` preset: searched, viewed an experience, enquired or booked.
        from plugins.installed.booking_marketplace.conversion_report import funnel_preset

        self.register_hook(events.ANALYTICS_FUNNELS, funnel_preset, priority=60)

        # The search index rebuilds after a listing, a place or a category changes (search.py).
        from django.db.models.signals import post_delete, post_save

        from plugins.installed.booking_marketplace import search as booking_search
        from plugins.installed.booking_marketplace.models import BookableService, Place
        from plugins.installed.catalog.models import Category

        for model in (BookableService, Place, Category):
            uid = f'booking_search_{model._meta.label_lower}'
            post_save.connect(booking_search.bump, sender=model, dispatch_uid=uid)
            post_delete.connect(booking_search.bump, sender=model, dispatch_uid=uid)

    def on_dashboard_create(self, value, **kwargs):
        """The top bar's New menu (DASHBOARD_CREATE)."""
        value.append(
            {
                'label': 'Experience',
                'url': '/dashboard/listings/new/',
                'icon': 'map',
                'order': 15,
                'capability': 'catalog.write',
            }
        )
        return value

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Experiences and stays (by name, address, place or region) in the
        dashboard's search box: a listing that has its catalog product opens there."""
        from django.urls import reverse

        from plugins import dashboard_search as ds
        from plugins.installed.booking_marketplace.models import (
            BookableService,
            Booking,
            Enquiry,
            Event,
            Place,
            Property,
            StayBooking,
            StayEnquiry,
        )

        base = '/dashboard/apps/booking_marketplace'
        person = ('customer_name', 'customer_email', 'customer_phone')
        for model, of, page, kind in (
            (Booking, 'service', 'bookings', 'Booking'),
            (StayBooking, 'property', 'stays', 'Stay'),
        ):
            ds.add(
                value,
                model.objects.select_related(of).order_by('-created_at'),
                query,
                words,
                fields=(*person, f'{of}__name'),
                text=('notes',),
                section='Bookings',
                kind='booking',
                icon='calendar',
                label=lambda b: b.customer_name or b.customer_email,
                hint=lambda b, of=of, kind=kind: f'{kind} · {getattr(b, of)} · {b.status}',
                url=lambda b, page=page: ds.one(f'{base}/{page}/', b),
            )
        for model, of in ((Enquiry, 'service'), (StayEnquiry, 'property')):
            ds.add(
                value,
                model.objects.select_related(of).order_by('-created_at'),
                query,
                words,
                fields=('name', 'email', 'phone', f'{of}__name'),
                text=('message',),
                section='Bookings',
                kind='enquiry',
                icon='message-circle',
                label=lambda e: e.name or e.email,
                hint=lambda e, of=of: f'Enquiry · {getattr(e, of)} · {e.status}',
                url=lambda e: ds.one(f'{base}/enquiries/?status=all', e),
            )
        # No dashboard page edits these yet: the hit opens the page guests see.
        for model, kind, page in (
            (Place, 'Place', 'place'),
            (Property, 'Hotel or apartment', 'stay_detail'),
            (Event, 'Event', 'event'),
        ):
            ds.add(
                value,
                model,
                query,
                words,
                fields=('name', 'slug', 'region'),
                text=('description',),
                section='Travel guide',
                kind='travel_page',
                icon='map-pin',
                capability='catalog.read',
                label=lambda x: x.name,
                hint=lambda x, kind=kind: f"{kind} · opens the shop's page",
                url=lambda x, page=page: reverse(f'booking_marketplace:{page}', args=[x.slug]),
            )
        ds.create(
            value, words, 'New listing', '/dashboard/listings/new/', capability='catalog.write'
        )
        return ds.add(
            value,
            BookableService,
            query,
            words,
            fields=('name', 'slug', 'location', 'region'),
            section='Listings',
            kind='listing',
            icon='map-pin',
            capability='catalog.read',
            label=lambda s: s.name,
            hint=lambda s: ' · '.join(x for x in (s.location, s.region) if x),
            url=lambda s: (
                f'/dashboard/products/{s.product_id}/'
                if s.product_id
                else f'/dashboard/listings/{s.pk}/edit/'
            ),
        )

    def on_health_checks(self, value, **kwargs):
        """HEALTH_CHECKS: the listings and an experience page load for a visitor."""
        from core.errors.health import fetch_failures  # noqa: PLC0415
        from plugins.installed.booking_marketplace.models import BookableService  # noqa: PLC0415

        paths = ['/shop/']
        slug = (
            BookableService.objects.filter(is_active=True)
            .order_by('pk')
            .values_list('slug', flat=True)
            .first()
        )
        if slug:
            paths.append(f'/bookings/{slug}/')
        failures = fetch_failures(paths)
        value.append(
            {'name': 'Booking pages load', 'ok': not failures, 'detail': '; '.join(failures)}
        )
        return value

    def contribute_agent_tools(self) -> list:
        from plugins.installed.booking_marketplace.agent_tools import (  # noqa: PLC0415
            bookings_conversions_tool,
            listings_search_tool,
            listings_update_tool,
        )

        return [listings_search_tool, listings_update_tool, bookings_conversions_tool]

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Bookings',
                slug='bookings',
                view='plugins.installed.booking_marketplace.dashboard.bookings_list',
                icon='calendar-check',
                section='orders',
                order=40,
                nav='main',
            ),
            DashboardPage(
                label='Enquiries',
                slug='enquiries',
                view='plugins.installed.booking_marketplace.dashboard.enquiries_list',
                icon='inbox',
                section='orders',
                order=45,
                nav='main',
            ),
            # What the enquiries and bookings add up to (v0.162.0): this app owns the data.
            DashboardPage(
                label='Conversions',
                slug='conversions',
                view='plugins.installed.booking_marketplace.dashboard.conversions_view',
                icon='trending-up',
                section='orders',
                order=46,
                nav='main',
            ),
            # Every experience and local good the storefront sells; the dashboard
            # had none of them (2026-10-14).
            DashboardPage(
                label='Listings',
                slug='listings',
                view='plugins.installed.booking_marketplace.dashboard_listings.listings_list',
                icon='map-pin',
                section='products',
                order=15,
                nav='main',
            ),
            DashboardPage(
                label='Stays',
                slug='stays',
                view='plugins.installed.booking_marketplace.dashboard.stays_list',
                icon='bed',
                section='products',
                order=61,
                nav='main',
            ),
        ]


def _on_staff_bar(value, obj=None, **kwargs):
    """STOREFRONT_STAFF_BAR: "Edit this listing" for the bookableservice the page shows."""
    if obj is None or obj._meta.label_lower != 'booking_marketplace.bookableservice':
        return value
    if any(item.get('kind') == 'edit' for item in value or []):
        return value
    from plugins.installed.booking_marketplace.dashboard_listings import edit_url

    url = edit_url(obj)
    return [*(value or []), {'kind': 'edit', 'label': 'Edit this listing', 'url': url}]
