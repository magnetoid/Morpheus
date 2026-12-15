"""Web Stories plugin manifest.

Generates a Google Web Stories AMP document per Product
(``/story/<slug>/``) from the product's images + metafields, and
embeds an ``<amp-story-player>`` thumbnail on the PDP.

Stories are **standalone + self-canonical** (Google's current Web Stories
guidance) — the PDP must NOT declare them via ``rel="amphtml"`` (that pairs an
article with its AMP twin and contradicts a self-canonical story, which is what
triggered the GSC "amp-story canonical error"). Discovery instead comes from:
  * Google Discover carousel
  * Google search 'Visual Stories'
  * the ``<amp-story-player>`` embed on the PDP (a normal link, not a pairing)
  * Story URLs in the main sitemap

Every Product save triggers a fresh build via ``services.ensure_story`` (plain text,
one idea per page, a 3:4 poster). The merchant's choices for one story (the product
editor's card, ``controls.py``) are applied on top of every build.
"""

from __future__ import annotations

from morpheus.app import Plugin, SettingsPanel, StorefrontBlock


class WebstoriesPlugin(Plugin):
    name = 'webstories'
    label = 'Web Stories'
    version = '0.3.0'
    description = (
        'Auto-generates Google-indexable AMP Web Stories from product '
        'images and embeds an <amp-story-player> on the product page.'
    )

    def ready(self) -> None:
        # Mount /story/<slug>/ at the storefront root (no /dashboard/
        # prefix) so the URL feels native and crawlers find it.
        self.register_urls(
            'plugins.installed.webstories.urls',
            prefix='',
            namespace='webstories',
        )
        from morpheus.core import MorpheusEvents
        from plugins.installed.webstories.sitemap import contribute_sitemap_urls

        self.register_hook(MorpheusEvents.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_hook(MorpheusEvents.SITEMAP_URLS, contribute_sitemap_urls, priority=50)
        self.register_hook(
            MorpheusEvents.PRODUCT_FORM_CARDS, self.on_product_form_cards, priority=86
        )
        self.register_hook(
            MorpheusEvents.PRODUCT_FORM_SAVED, self.on_product_form_saved, priority=86
        )

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Web stories (by title) in the dashboard's search box: a story is edited on
        its product."""
        from plugins import dashboard_search as ds
        from plugins.installed.webstories.models import WebStory

        return ds.add(
            value,
            WebStory.objects.select_related('product'),
            query,
            words,
            fields=('title',),
            text=('summary',),
            section='Stories',
            kind='web_story',
            icon='image',
            capability='catalog.write',
            label=lambda s: s.title or s.product.name,
            hint=lambda s: 'Web story' if s.is_published else 'Web story · hidden',
            url=lambda s: f'/dashboard/products/{s.product_id}/#webstory-card',
        )

    def on_product_form_cards(self, value, product=None, **kwargs):
        """The editor's "Web story" card, once the product exists."""
        if product is None or product._state.adding:
            return value
        from plugins.installed.webstories.controls import editor_pages
        from plugins.installed.webstories.models import WebStory

        story = WebStory.objects.filter(product=product).first()
        plays = bool(story and story.is_published and story.panels and product.status == 'active')
        pages = editor_pages(product, story) if product.images.exists() else []
        if plays:
            status = f'On the shop, {story.panel_count} pages' + (
                ', listed by search engines.' if story.is_indexable else ', not listed by search.'
            )
        elif story and not story.is_published:
            status = 'Hidden.'
        else:
            status = 'Built once the product is active and has a photo.'
        value.append(
            {
                'template': 'webstories/_product_form_card.html',
                'context': {
                    'webstory': {
                        'shown': story.is_published if story else True,
                        'in_search': story.in_search if story else True,
                        'url': f'/story/{product.slug}/' if plays else '',
                        'status': status,
                        'pages': pages,
                    }
                },
                'order': 86,
            }
        )
        return value

    def on_product_form_saved(self, product=None, post=None, **kwargs):
        from plugins.installed.webstories.controls import save_from_form

        save_from_form(product, post)

    def contribute_agent_tools(self) -> list:
        from plugins.installed.webstories.agent_tools import (
            webstories_get_tool,
            webstories_set_tool,
        )

        return [webstories_get_tool, webstories_set_tool]

    def contribute_storefront_blocks(self) -> list[StorefrontBlock]:
        # Render the story-player thumbnail BELOW the long description, centered.
        # NOTE: must be `contribute_storefront_blocks` (the base-class
        # contract). A method named `storefront_blocks` is silently
        # ignored by the plugin registry.
        return [
            StorefrontBlock(
                slot='pdp_below_long_description',
                template='storefront/blocks/_webstory_embed.html',
                priority=40,
            ),
            # A booking page (an experience is a catalog Product extended by the booking
            # app); the page puts its `product` in the context like a PDP.
            StorefrontBlock(
                slot='listing_below_description',
                template='storefront/blocks/_webstory_embed.html',
                priority=40,
            ),
        ]

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'show_pdp_embed': {
                    'type': 'boolean',
                    'title': 'Show the story card on product pages',
                    'description': (
                        'The tappable story preview under the long description. '
                        'Stories stay at /story/<product>/ and in the sitemap either way.'
                    ),
                    'default': True,
                },
                'index_stories': {
                    'type': 'boolean',
                    'title': 'Let search engines index the stories',
                    'description': (
                        'Off: every story says "noindex, follow" and leaves the sitemap, '
                        "so the stories don't compete with your product pages in search. "
                        'They still play, and links to them keep working.'
                    ),
                    'default': True,
                },
            },
        }

    def contribute_settings_panel(self) -> SettingsPanel:
        # Until v0.93.0 this was a method named `settings_panel` — not the
        # contract name — so the panel never showed, and none of its three
        # keys was read by anything.
        return SettingsPanel(
            label='Web Stories',
            description=(
                'A story per product, rebuilt whenever the product or its photos '
                'change: the photos, the opening lines, the key points and a link '
                'back to the product.'
            ),
            schema=self.get_config_schema(),
            category='storefront',
        )
