from core.images import (
    ASPECT_RATIOS,
    DEFAULT_ASPECT_RATIO,
    DEFAULT_FIT,
    DEFAULT_QUALITY,
    FIT_MODES,
    MAX_QUALITY,
    MIN_QUALITY,
)
from morpheus.app import Plugin, SettingsPanel, StorefrontBlock
from morpheus.core import events


class CatalogPlugin(Plugin):
    name = 'catalog'
    # The give-away switch is read by the cart and every card, in every worker.
    config_fresh_s = 10.0
    label = 'Product Catalog'
    version = '1.1.0'
    description = 'Products, categories, collections, variants, attributes, and reviews.'
    has_models = True

    def ready(self):
        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_hook(events.STORE_FACTS, self.on_store_facts, priority=20)
        self.register_graphql_extension('plugins.installed.catalog.graphql.queries')
        # GDPR slice: contribute this plugin's data to the export/erasure.
        from plugins.installed.catalog import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=20)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=20)
        self.register_hook(events.RESTORE_LOSSES, self.on_restore_losses, priority=30)
        self.register_graphql_extension('plugins.installed.catalog.graphql.mutations')
        # Dashboard-home tiles: active-products KPI, top-products panel,
        # first-product setup step.
        self.register_hook(events.DASHBOARD_KPIS, self.on_dashboard_kpis, priority=20)
        self.register_hook(events.DASHBOARD_HOME_PANELS, self.on_dashboard_panels, priority=20)
        self.register_hook(events.DASHBOARD_SETUP_STEPS, self.on_setup_steps, priority=10)
        # Morpheus Brain: contribute the catalog content-gap counts.
        self.register_hook(events.BRAIN_SIGNALS, self.on_brain_signals, priority=50)
        # Product text a shopper reads, for the store's other languages (core.i18n).
        self.register_hook(events.TRANSLATABLE_CONTENT, self.on_translatable_content, priority=10)
        # What a bundle holds: its card on the product editor (v0.232.0).
        self.register_hook(events.PRODUCT_FORM_CARDS, self.on_product_form_cards, priority=46)
        self.register_hook(events.PRODUCT_FORM_SAVED, self.on_product_form_saved, priority=46)
        # A draft with a publish date goes live within a minute of it.
        self.register_celery_beat(
            'catalog:publish_due', {'task': 'catalog.publish_due', 'schedule': 60}
        )
        # Search words (R16): nightly, for the changes that skip a save.
        self.register_celery_beat(
            'catalog:refresh_search_text',
            {'task': 'catalog.refresh_search_text', 'schedule': 24 * 60 * 60},
        )
        from plugins.installed.catalog import signals  # noqa - register signals

    def on_upgrade(self, previous: str) -> None:
        # 1.1.0 (v0.238.0) added the stored search words: write them for every
        # product, with the apps that add words (PRODUCT_SEARCH_TEXT) running.
        from plugins.installed.catalog.search.fulltext import refresh_all  # noqa: PLC0415

        refresh_all()

    def on_product_form_cards(self, value, product=None, **kwargs):
        """PRODUCT_FORM_CARDS: "In this bundle", rendered for every product and shown
        by the editor's type switch only while the type is Bundle."""
        from plugins.installed.catalog.bundles import components  # noqa: PLC0415

        lines = components(product) if product is not None else []
        rows = [
            {
                'code': (
                    line.variant.sku if line.variant else line.product.sku or line.product.slug
                ),
                'quantity': line.quantity,
            }
            for line in lines
        ]
        value.append(
            {
                'template': 'catalog/dashboard/_bundle_card.html',
                'context': {
                    'bundle_lines': rows or [{'code': '', 'quantity': 1}],
                    'bundle_names': ', '.join(str(x) for x in lines) if lines else '',
                },
                'order': 46,
            }
        )
        return value

    def on_product_form_saved(self, product=None, post=None, request=None, **kwargs):
        """PRODUCT_FORM_SAVED: store the card's rows. A product that is not a bundle
        keeps none: the hidden card still posts when the type was switched away."""
        from plugins.installed.catalog import bundles  # noqa: PLC0415

        if product is None or post is None or not post.get('bundle_card'):
            return
        if not bundles.is_bundle(product):
            return
        codes = post.getlist('bundle_code')
        qtys = post.getlist('bundle_qty')
        rows = [
            {'code': code, 'quantity': qtys[i] if i < len(qtys) else 1}
            for i, code in enumerate(codes)
        ]
        try:
            bundles.set_components(product, rows)
        except bundles.BundleError as e:
            if request is not None:
                from django.contrib import messages  # noqa: PLC0415

                messages.error(request, f'The bundle was not changed: {e}')

    def on_translatable_content(self, value, **kwargs):
        """TRANSLATABLE_CONTENT — a product's text (an experience's included, a service
        Product) and a category's."""
        from plugins.installed.catalog.models import Category, Product

        return [
            *(value or []),
            {
                'key': 'catalog.product',
                'model': Product,
                'label': 'Products',
                'fields': {
                    'name': 'text',
                    'short_description': 'html',
                    'description': 'html',
                    'meta_title': 'text',
                    'meta_description': 'text',
                },
                'queryset': lambda: Product.objects.filter(status='active'),
                'url': lambda product: f'/products/{product.slug}/',
            },
            {
                'key': 'catalog.category',
                'model': Category,
                'label': 'Categories',
                'fields': {
                    'name': 'text',
                    'description': 'text',
                    'long_description': 'html',
                    'meta_title': 'text',
                    'meta_description': 'text',
                },
                'queryset': lambda: Category.objects.filter(is_active=True),
                'url': lambda category: f'/category/{category.slug}/',
            },
        ]

    def on_store_facts(self, value, **kwargs):
        """STORE_FACTS: the currency most active products sell in, none without one.

        Asked of ``display_price``, so a variable product counts at its variants'
        price, never its parent's placeholder. The newest 200 decide.
        """
        from collections import Counter

        from core.store_facts import fact
        from plugins.installed.catalog.models import Product

        products = (
            Product.objects.filter(status='active')
            .defer('description', 'short_description')
            .prefetch_related('variants')
            .order_by('-created_at')[:200]
        )
        seen = Counter(str(p.display_price.currency) for p in products if p.display_price)
        if not seen:  # every one is free: the price still names a currency
            seen = Counter(str(p.price.currency) for p in products if p.price is not None)
        return [*value, fact('currency', 'Prices in', seen.most_common(1)[0][0])] if seen else value

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Products (by name, SKU, slug, or a variant's SKU or barcode), categories
        and collections, in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.catalog.models import Category, Collection, Product

        ds.add(
            value,
            Product.objects.distinct(),
            query,
            words,
            fields=('name', 'sku', 'slug', 'variants__sku', 'variants__barcode'),
            text=('short_description', 'description', 'tags__name'),
            section='Products',
            kind='product',
            icon='package',
            capability='catalog.write',
            label=lambda p: p.name,
            hint=lambda p: ' · '.join(x for x in (p.sku, p.status) if x),
            url=lambda p: f'/dashboard/products/{p.pk}/',
        )
        ds.add(
            value,
            Category,
            query,
            words,
            fields=('name', 'slug'),
            section='Categories',
            kind='category',
            icon='folder',
            capability='catalog.write',
            label=lambda c: c.name,
            hint=lambda c: 'Category',
            url=lambda c: f'/dashboard/categories/{c.pk}/edit/',
        )
        ds.create(
            value, words, 'New category', '/dashboard/categories/new/', capability='catalog.write'
        )
        ds.create(
            value,
            words,
            'New collection',
            '/dashboard/collections/new/',
            capability='catalog.write',
        )
        return ds.add(
            value,
            Collection,
            query,
            words,
            fields=('name', 'slug'),
            section='Collections',
            kind='collection',
            icon='layers',
            label=lambda c: c.name,
            hint=lambda c: 'Collection',
            url=lambda c: f'/dashboard/collections/{c.pk}/edit/',
        )

    def on_restore_losses(self, value, since=None, **kwargs):
        """RESTORE_LOSSES: the products added or changed since the backup was made."""
        from plugins.installed.catalog.models import Product  # noqa: PLC0415

        changed = Product.objects.filter(updated_at__gt=since)
        value.append({'label': 'products added or changed', 'count': changed.count()})
        return value

    def on_brain_signals(self, value, **kwargs):
        """Merge the catalog content-gap slice into the Brain snapshot —
        active-product count and how many lack a description (→ content.catalog)."""
        from contextlib import suppress  # noqa: PLC0415

        with suppress(Exception):
            from django.db.models import Q  # noqa: PLC0415

            from plugins.installed.catalog.models import Product  # noqa: PLC0415

            active = Product.objects.filter(status='active')
            value.setdefault('content', {})['catalog'] = {
                'total': active.count(),
                'missing_desc': active.filter(
                    Q(description__isnull=True) | Q(description='')
                ).count(),
            }
        return value

    def on_dashboard_kpis(self, value, date_range=None, **kwargs):
        """Append the active-products KPI tile."""
        from plugins.installed.catalog.models import Product  # noqa: PLC0415

        value.append(
            {
                'label': 'Active products',
                'capability': 'catalog.read',
                'value': f'{Product.objects.filter(status="active").count():,}',
                'delta': '',
                'trend': 'flat',
                'icon': 'package',
                'series': None,
                'hint': 'Number of products currently visible on the storefront.',
            }
        )
        return value

    def on_dashboard_panels(self, value, date_range=None, **kwargs):
        """Fold the top-products panel into the home context."""
        from plugins.installed.catalog.models import Product  # noqa: PLC0415

        value['top_products'] = list(
            Product.objects.filter(status='active').order_by('-created_at')[:5]
        )
        return value

    def on_setup_steps(self, value, **kwargs):
        """Append the 'add your first product' first-run step."""
        from plugins.installed.catalog.models import Product  # noqa: PLC0415

        value.append(
            {
                'key': 'product',
                'label': 'Add your first product',
                'hint': 'Create a product to put on the shelf.',
                'url': '/dashboard/products/new/',
                'done': Product.objects.exists(),
            }
        )
        return value

    def get_config_schema(self):
        """Store-wide image settings, and whether printed copies priced 0 are given away.

        Stored under PluginConfig['catalog'] and read through ONE resolver,
        `core/images.py`, so the dashboard, the themes and the variant
        pipeline cannot drift apart on what shape an image is.

        Two keys were removed in v0.71.0 because nothing read them — the
        "a settings field with no consumer is a lie" landmine, twice over:
        `grid_image_width/height` (the on-demand `/img/<fmt>/<w>/` resizer
        behind `seo_responsive_image` does listing sizes, so these were
        redundant) and `og_image_width/height` (nothing on this platform
        GENERATES an og:image — `SeoMeta.og_image` is a URL the merchant
        supplies, so a size setting described an image that never existed).
        """
        return {
            'type': 'object',
            'properties': {
                'give_away_print': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Give away printed copies priced 0',
                    'description': (
                        'Off: an edition that ships and has no price takes the '
                        "product's price, and is not sold while the product has none. "
                        'On: such an edition of a product priced 0 is given away like a '
                        'free download: shown as Free and added to the basket at 0. '
                        'Shipping is still charged at your rates.'
                    ),
                },
                'image_aspect_ratio': {
                    'type': 'string',
                    'enum': list(ASPECT_RATIOS),
                    'default': DEFAULT_ASPECT_RATIO,
                    'title': 'Image shape',
                    'description': (
                        'The frame every product image is shown in — product list, '
                        'media library, cover slot and storefront cards. Square suits '
                        'most catalogues; portrait suits books and posters. "Original" '
                        'imposes no frame and lets each image keep its own proportions.'
                    ),
                },
                'image_fit': {
                    'type': 'string',
                    'enum': list(FIT_MODES),
                    'default': DEFAULT_FIT,
                    'title': 'How images fill the frame',
                    'description': (
                        'Fill crops the edges so the frame is never empty. Fit shows the '
                        'whole image and leaves margins — safer for artwork and labels '
                        'where an edge crop loses something.'
                    ),
                },
                'image_quality': {
                    'type': 'integer',
                    'default': DEFAULT_QUALITY,
                    'minimum': MIN_QUALITY,
                    'maximum': MAX_QUALITY,
                    'title': 'Image quality',
                    'description': (
                        'Encoder quality for generated variants, 40–100. Lower means '
                        'smaller files and faster pages; above ~90 the extra bytes buy '
                        'very little a shopper can see.'
                    ),
                },
                'crop_to_aspect_ratio': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Crop uploads to the chosen shape',
                    'description': (
                        'Off by default: the frame already crops visually without '
                        'altering the file. Turn this on to bake the crop into the '
                        'stored variant and save the bytes outside it — it cannot be '
                        'undone for images already processed.'
                    ),
                },
                'default_image_format': {
                    'type': 'string',
                    'enum': ['webp', 'avif', 'jpg'],
                    'default': 'webp',
                    'title': 'Default image format',
                    'description': 'Pre-generated variant served from the storefront. WebP works everywhere; AVIF is smaller but slightly newer.',
                },
                'pdp_image_width': {
                    'type': 'integer',
                    'default': 800,
                    'title': 'PDP image width (px)',
                    'description': 'Width of the product detail page hero variant. Portrait books typically pair with 1200 height.',
                },
                'pdp_image_height': {
                    'type': 'integer',
                    'default': 1200,
                    'title': 'PDP image height (px)',
                },
                'enable_avif_variant': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Generate AVIF alongside WebP',
                    'description': 'AVIF is smaller but takes longer to encode and has spottier browser support. Off by default.',
                },
                # Read by catalog/brand.py:product_brand for the product page's
                # structured data and every channel feed (v0.163.0).
                'default_brand': {
                    'type': 'string',
                    'default': '',
                    'title': 'Default brand',
                    'description': (
                        'The brand of products that name none of their own (a book names its '
                        'publisher). Set it only if you make or label what you sell; left '
                        'empty, no brand is claimed.'
                    ),
                },
            },
        }

    def contribute_agent_tools(self) -> list:
        from plugins.installed.catalog.agent_tools import (  # noqa: PLC0415
            list_translations_tool,
            products_bulk_edit_tool,
            products_bundle_tool,
            products_count_tool,
            products_create_variants_tool,
            products_duplicate_tool,
            products_get_tool,
            products_price_history_tool,
            products_schedule_publish_tool,
            products_search_tool,
            products_set_bundle_tool,
            products_update_price_tool,
            products_update_status_tool,
            translate_product_tool,
        )
        from plugins.installed.catalog.collection_tools import (  # noqa: PLC0415
            collections_create_tool,
            collections_delete_tool,
            collections_get_tool,
            collections_list_tool,
            collections_update_tool,
        )
        from plugins.installed.catalog.shopper_tools import (  # noqa: PLC0415
            shop_get_product_tool,
            shop_search_products_tool,
        )

        return [
            shop_search_products_tool,
            shop_get_product_tool,
            collections_list_tool,
            collections_get_tool,
            collections_create_tool,
            collections_update_tool,
            collections_delete_tool,
            products_search_tool,
            products_count_tool,
            products_get_tool,
            products_price_history_tool,
            products_update_status_tool,
            products_update_price_tool,
            products_duplicate_tool,
            products_schedule_publish_tool,
            products_bulk_edit_tool,
            products_create_variants_tool,
            products_bundle_tool,
            products_set_bundle_tool,
            translate_product_tool,
            list_translations_tool,
        ]

    def contribute_storefront_blocks(self) -> list:
        # The EU Omnibus note under a sale price: every theme renders this slot.
        return [
            StorefrontBlock(
                slot='pdp_below_price',
                template='catalog/blocks/prior_price.html',
                priority=10,
                context_keys=['product'],
            ),
            # What a bundle holds, under its price (v0.232.0).
            StorefrontBlock(
                slot='pdp_below_price',
                template='catalog/blocks/bundle_contents.html',
                priority=20,
                context_keys=['product'],
            ),
        ]

    def contribute_settings_panel(self):
        return SettingsPanel(
            # Named after the app, not its first settings: as "Images" the free
            # print switch (v0.184.0) sat where no merchant looked for it.
            label='Catalog',
            description='Whether printed copies priced 0 are given away, the brand product pages name, and the shape, fill, size, format and quality of product images.',
            schema=self.get_config_schema(),
            category='products',
        )
