"""Book Product plugin manifest."""

# ruff: noqa: PLC0415
from __future__ import annotations

from morpheus.app import Plugin, StorefrontBlock
from morpheus.core import events


class BookProductPlugin(Plugin):
    name = 'book_product'
    label = 'Book Product'
    version = '0.3.0'
    description = (
        'Book product-type extension: author, print/paper type, page count, '
        'a cover-PDF 3D preview, and a dashboard book widget. Book attributes '
        'live on a real model instead of meta tags.'
    )
    has_models = True
    requires = ['catalog']
    # The social-card switch and look are read by the web process (product
    # pages) and the worker (drawing); 30 s keeps the two in step after a save.
    config_fresh_s = 30.0

    def ready(self) -> None:
        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        # Contribute the "Book details" card into the dashboard product form via
        # the modular extension point (PRODUCT_FORM_CARDS) and persist it on save
        # (PRODUCT_FORM_SAVED) — so the card lives in this plugin and DISABLING
        # book_product removes it, with no hard-coded import in admin_dashboard
        # (ADR 0023). Was previously a try/except import in product_edit, which
        # only guarded ImportError and so survived a disable.
        self.register_hook(events.PRODUCT_FORM_CARDS, self.on_product_form_cards, priority=40)
        self.register_hook(events.PRODUCT_FORM_SAVED, self.on_product_form_saved, priority=40)
        self.register_hook(events.PRODUCT_DUPLICATED, self.on_product_duplicated, priority=40)
        # This app owns a whole family of storefront URLs (/genre/…, /topic/…,
        # /publisher/…, /series/…, /format/…, the taxonomy index pages) that the
        # SEO layer would otherwise see as anonymous static pages — no ItemList,
        # no author entity, no per-term meta. Answering SEO_RESOLVE_PAGE tells it
        # what they are, without seo importing this app.
        self.register_hook(events.SEO_RESOLVE_PAGE, self.on_seo_resolve_page, priority=40)
        # The all-books page's genre/topic/author/format/length filters.
        self.register_hook(events.LISTING_FACETS, self.on_listing_facets, priority=40)
        # A storefront book card's genre, author and formats (cards.py).
        self.register_hook(events.PRODUCT_CARD_META, self.on_product_card_meta, priority=40)
        # The dashboard product list's Author and Genres columns (list_columns.py).
        self.register_hook(events.PRODUCT_LIST_COLUMNS, self.on_product_list_columns, priority=40)
        # A book's brand is its publisher (catalog/brand.py: structured data, feeds).
        self.register_hook(events.PRODUCT_BRAND, self.on_product_brand, priority=40)
        # Where a book may be sold (core/sale_countries.py applies it).
        from plugins.installed.book_product.sale_rules import on_product_sale_countries

        self.register_hook(events.PRODUCT_SALE_COUNTRIES, on_product_sale_countries, priority=40)
        # A book is found by its author, publisher and series (search_text.py, R16).
        from plugins.installed.book_product import search_text

        self.register_hook(
            events.PRODUCT_SEARCH_TEXT, search_text.on_product_search_text, priority=40
        )
        search_text.connect()
        # Genres and authors in the storefront's search dropdown (search_suggestions.py).
        self.register_hook(events.SEARCH_SUGGESTIONS, self.on_search_suggestions, priority=40)
        # A book's genre page as its product page's parent crumb (breadcrumbs.py).
        self.register_hook(
            events.PRODUCT_BREADCRUMB_CATEGORY, self.on_product_breadcrumb_category, priority=40
        )
        # A translated work's editions name each other as hreflang alternates —
        # added to the head document after seo has decided the page (priority
        # 60 > seo's 50), never printed by a theme beside it.
        from plugins.installed.book_product.head import on_storefront_head

        self.register_hook(events.STOREFRONT_HEAD, on_storefront_head, priority=60)
        # Full GraphQL control: bookProduct query + setBookProduct mutation.
        self.register_graphql_extension('plugins.installed.book_product.graphql.queries')
        self.register_graphql_extension('plugins.installed.book_product.graphql.mutations')
        # Storefront routes: taxonomy index pages (/authors/, /publishers/,
        # /series/, /imprints/) listing every term, plus per-value facet pages
        # (/publisher/<slug>/, /series/, /imprint/, /format/, /language/) — each
        # listing the books carrying that attribute value.
        self.register_urls(
            'plugins.installed.book_product.urls', prefix='', namespace='book_product'
        )
        # Dashboard: Book taxonomies (per-term SEO editing) under Products.
        self.register_urls(
            'plugins.installed.book_product.urls_dashboard',
            prefix='dashboard/book-taxonomies/',
            namespace='book_product_dashboard',
        )
        # Bulk taxonomy-copy backfill runs on the worker (one LLM call per term).
        self.register_celery_tasks('plugins.installed.book_product.tasks')
        # Storefront nav for Genres/Topics. Contributed (not listed in
        # settings.TEMPLATES) so it runs only while this app is active — a
        # non-book store that disables the vertical then executes none of it,
        # instead of querying unloaded Genre/Topic models every request.
        from plugins.installed.book_product.context_processors import nav_genres, nav_topics

        self.register_context_processor(nav_genres)
        self.register_context_processor(nav_topics)

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Books by author, subtitle, publisher, imprint or series, and the genres,
        topics, authors, publishers and series pages, in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.book_product.models import (
            BookProduct,
            BookTaxonomyTerm,
            Genre,
            Topic,
        )

        ds.add(
            value,
            BookProduct.objects.select_related('product'),
            query,
            words,
            fields=('author', 'subtitle', 'publisher', 'imprint', 'series'),
            section='Books',
            kind='book',
            icon='book-open',
            capability='catalog.write',
            label=lambda b: b.product.name,
            hint=lambda b: ' · '.join(
                x for x in (f'by {b.author}' if b.author else '', b.series) if x
            ),
            url=lambda b: f'/dashboard/products/{b.product_id}/',
        )
        for model, kind in ((Genre, 'genre'), (Topic, 'topic')):
            ds.add(
                value,
                model,
                query,
                words,
                fields=('name', 'slug'),
                section='Books',
                kind=kind,
                icon='tags',
                capability='catalog.write',
                label=lambda t: t.name,
                hint=lambda t, kind=kind: kind.title(),
                url=lambda t, kind=kind: (
                    f'/dashboard/book-taxonomies/curated/{kind}/{t.slug}/edit/'
                ),
            )
        return ds.add(
            value,
            BookTaxonomyTerm,
            query,
            words,
            fields=('name', 'slug'),
            section='Books',
            kind='book_term',
            icon='tags',
            capability='catalog.write',
            label=lambda t: t.name,
            hint=lambda t: t.taxonomy.title(),
            url=lambda t: f'/dashboard/book-taxonomies/{t.taxonomy}/{t.slug}/edit/',
        )

    # Every route this app mounts, and what it is in SEO terms. Author landings
    # are entity pages (they get a Person node); the rest are listings of books
    # sharing an attribute. The index pages list terms rather than books, but
    # they are still listings.
    _SEO_KINDS = {
        'genre': 'genre',
        'topic': 'topic',
        'publisher': 'publisher',
        'series': 'series',
        'imprint': 'imprint',
        'format': 'format',
        'language': 'language',
        'author': 'author',
        'genres': 'genres',
        'topics': 'topics',
        'authors': 'authors',
        'publishers': 'publishers',
        'series_index': 'series',
        'imprints': 'imprints',
    }

    def on_product_brand(self, value, product=None, **_):
        from plugins.installed.book_product.compat import book_attrs

        if value or product is None or isinstance(product, dict):
            return value
        return str((book_attrs(product) or {}).get('publisher') or '').strip() or value

    def on_product_list_columns(self, value, products=None, **kwargs):
        from plugins.installed.book_product.list_columns import on_product_list_columns

        return on_product_list_columns(value, products=products, **kwargs)

    def on_product_card_meta(self, value, product=None, **_):
        from plugins.installed.book_product.cards import card_meta

        return {**(value or {}), **card_meta(product)}

    def on_product_breadcrumb_category(self, value, product=None, request=None, **_):
        from plugins.installed.book_product.breadcrumbs import genre_crumbs

        return genre_crumbs(product, request) or value

    def on_search_suggestions(self, value, words=(), **_):
        from plugins.installed.book_product.search_suggestions import answer

        return answer(list(value or []), list(words))

    def on_listing_facets(self, value, params=None, surface='', **_):
        from plugins.installed.book_product.listing_facets import answer

        return answer(value, params)

    def on_seo_resolve_page(self, value, request=None, context=None, **kwargs):
        """Claim this app's storefront URLs for the SEO layer.

        Returns the incoming value untouched unless the URL is ours — the filter
        is first-answer-wins, so a handler that claims too much would silently
        take another app's pages.
        """
        if value is not None or request is None:
            return value
        url_name = getattr(getattr(request, 'resolver_match', None), 'url_name', '') or ''
        namespace = getattr(getattr(request, 'resolver_match', None), 'namespace', '') or ''
        if namespace != self.name or url_name not in self._SEO_KINDS:
            return value
        # From CORE, not from the seo app: this app does not depend on seo and
        # must still describe its own pages when seo is disabled (the filter
        # simply has no subscriber then).
        from core.seo_page import KIND_LISTING, SeoPage  # noqa: PLC0415

        ctx = context or {}
        return SeoPage(
            kind=KIND_LISTING,
            subtype=self._SEO_KINDS[url_name],
            path=request.get_full_path(),
            title=str(ctx.get('seo_title') or ''),
            description=str(ctx.get('seo_description') or ''),
            og_type='profile' if url_name == 'author' else 'website',
            context=ctx,
        )

    def on_product_duplicated(self, source=None, product=None, **kwargs):
        """PRODUCT_DUPLICATED: the copy's book details, where it may be sold included.

        Its cover is a file of its own, its social card is drawn again, and it is not
        an edition of the work: two in one language would both answer the switcher."""
        from django.db import transaction

        from plugins.installed.book_product.models import BookProduct
        from plugins.installed.catalog.duplicate import copied_values, copy_file

        book = BookProduct.objects.filter(product=source).first()
        if book is None:
            return
        skip = {
            *('id', 'product', 'translation_of', 'cover_pdf', 'created_at', 'updated_at'),
            *('social_card', 'social_card_key'),
        }
        with transaction.atomic():
            mine = BookProduct.objects.filter(product=product).first() or BookProduct(
                product=product
            )
            for field, value in copied_values(book, skip).items():
                setattr(mine, field, value)
            copy_file(book.cover_pdf, mine.cover_pdf)
            mine.save()
            mine.genres.set(book.genres.all())
            mine.topics.set(book.topics.all())

    def on_product_form_cards(self, value, product=None, **kwargs):
        """Contribute the 'Book details' card. Shown for every product (any
        product can be made a book via this card's `book_submitted` marker)."""
        from plugins.installed.book_product.dashboard import book_widget_context

        value.append(
            {
                'template': 'book_product/_product_form_card.html',
                'context': {'book_widget': book_widget_context(product)},
                'order': 40,
            }
        )
        return value

    def on_product_form_saved(self, product=None, post=None, files=None, **kwargs):
        """Persist the book fields submitted with the product form."""
        if product is None or post is None:
            return
        from plugins.installed.book_product.dashboard import save_book_fields

        save_book_fields(product, post, files, request=kwargs.get('request'))
        # A saved book gets its social card drawn now rather than on the next
        # page view (nothing is drawn when its inputs did not change).
        from django.db import transaction

        from plugins.installed.book_product import social_cards
        from plugins.installed.book_product.models import BookProduct

        book_id = BookProduct.objects.filter(product=product).values_list('pk', flat=True).first()
        if book_id and social_cards.enabled():
            transaction.on_commit(lambda: social_cards.request_card(book_id))

    def get_config_schema(self) -> dict:
        from plugins.installed.book_product.social_cards import DEFAULT_ACCENT, DEFAULT_BACKGROUND

        return {
            'type': 'object',
            'properties': {
                'social_cards': {
                    'type': 'boolean',
                    'title': 'Social cards for books',
                    'description': (
                        'A shared book page shows a 1200×630 card: the whole cover, the title, '
                        'the author and the start of the description, drawn from what the book '
                        'already holds. Off, it shows the cover photo. A share image picked for '
                        'a product in its SEO card always wins.'
                    ),
                    'default': False,
                },
                'social_card_eyebrow': {
                    'type': 'string',
                    'title': 'Line above the title',
                    'description': 'Small capitals above the title, e.g. a collection name. Empty, none.',
                    'default': '',
                },
                'social_card_wordmark': {
                    'type': 'string',
                    'title': 'Name at the bottom',
                    'description': 'Printed small under the text. Empty, the store name.',
                    'default': '',
                },
                'social_card_background': {
                    'type': 'string',
                    'title': 'Card background colour',
                    'description': f'A hex colour such as {DEFAULT_BACKGROUND}.',
                    'default': DEFAULT_BACKGROUND,
                },
                'social_card_accent': {
                    'type': 'string',
                    'title': 'Card accent colour',
                    'description': f'Frame, lines, author and the line above the title, e.g. {DEFAULT_ACCENT}.',
                    'default': DEFAULT_ACCENT,
                },
            },
        }

    def contribute_settings_panel(self):
        from morpheus.app import SettingsPanel

        return SettingsPanel(
            label='Books',
            description="The book app's features and options.",
            schema=self.get_config_schema(),
            category='products',
        )

    def contribute_agent_tools(self) -> list:
        from plugins.installed.book_product import agent_tools as tools

        return [
            tools.render_social_card_tool,
            tools.sale_countries_tool,
            tools.set_sale_countries_tool,
            tools.authors_without_death_year_tool,
            tools.set_author_death_years_tool,
            tools.apply_sale_suggestions_tool,
            tools.sale_rules_to_review_tool,
        ]

    def contribute_dashboard_pages(self) -> list:
        from morpheus.app import DashboardPage  # noqa: PLC0415

        return [
            DashboardPage(
                label='Book taxonomies',
                slug='book-taxonomies',
                view='plugins.installed.book_product.dashboard_taxonomies.taxonomies_list',
                icon='tags',
                # A tab of the Products section, after the shell's own tabs
                # (order) — the app owns its placement (ADR 0016).
                section='products',
                order=60,
                nav='main',
                url='/dashboard/book-taxonomies/',
            ),
        ]

    def contribute_storefront_blocks(self) -> list[StorefrontBlock]:
        # Book details + 3D cover preview on the PDP. Self-gates on a
        # BookProduct existing (the template renders nothing otherwise), so it
        # disappears with the plugin.
        return [
            StorefrontBlock(
                slot='pdp_below_form',
                template='storefront/blocks/_book_pdp.html',
                priority=40,
                context_keys=['product'],
            ),
            # Where the book may be sold (v0.205.0); renders nothing for a book sold
            # everywhere, and its script stops a download the visitor may not buy.
            StorefrontBlock(
                slot='pdp_below_price',
                template='storefront/blocks/_book_sale_countries.html',
                priority=30,
                context_keys=['product'],
            ),
        ]
