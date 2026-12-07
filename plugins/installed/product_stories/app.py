"""Product Stories — editable scroll-snap storytelling blocks on the PDP."""

from __future__ import annotations

from morpheus.app import DashboardPage, Plugin, StorefrontBlock


class ProductStoriesPlugin(Plugin):
    name = 'product_stories'
    label = 'Product Stories'
    version = '1.0.0'
    description = (
        'Scroll-snap "why you\'ll love it" story blocks on the product page — '
        'image + heading + body, ordered per product, editable in the dashboard.'
    )
    has_models = True
    requires = ['catalog']

    def ready(self) -> None:
        self.register_urls(
            'plugins.installed.product_stories.urls_dashboard',
            prefix='dashboard/stories/',
            namespace='product_stories',
        )
        from morpheus.core import events

        self.register_hook(events.PRODUCT_FORM_CARDS, self.on_product_form_cards, priority=87)

    def on_product_form_cards(self, value, product=None, **kwargs):
        """The editor's way to the product's story panels."""
        if product is None or product._state.adding:
            return value
        value.append(
            {
                'template': 'product_stories/_product_form_card.html',
                'context': {'story_panels': product.story_blocks.filter(is_active=True).count()},
                'order': 87,
            }
        )
        return value

    def contribute_storefront_blocks(self) -> list:
        # Renders on the real, theme-honoured slot (above the long description).
        return [
            StorefrontBlock(
                slot='pdp_above_long_description',
                template='product_stories/blocks/story_rail.html',
                priority=30,
                context_keys=['product'],
            ),
        ]

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Stories',
                slug='stories',
                view='plugins.installed.product_stories.dashboard.stories_index',
                icon='book-open',
                section='content',
                order=60,
                url='/dashboard/stories/',
            ),
        ]

    def contribute_agent_tools(self) -> list:
        from plugins.installed.product_stories.agent_tools import (
            stories_add_block_tool,
            stories_list_blocks_tool,
        )

        return [stories_list_blocks_tool, stories_add_block_tool]
