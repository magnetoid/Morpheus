"""Product videos plugin manifest."""

from __future__ import annotations

from morpheus.app import Plugin, StorefrontBlock
from morpheus.core import MorpheusEvents


class ProductVideosPlugin(Plugin):
    name = 'product_videos'
    label = 'Product videos'
    version = '0.1.0'
    description = (
        'Attach one or more videos to a product. Rendered on the storefront PDP '
        'just above the long description. Auto-embeds YouTube + Vimeo URLs; '
        'falls back to raw <iframe> HTML for anything unusual. Edit via Django admin.'
    )
    has_models = True
    requires = ['catalog']

    def ready(self) -> None:
        self.register_hook(MorpheusEvents.DASHBOARD_SEARCH, self.on_dashboard_search)

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Product videos (by title or address) in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.product_videos.models import ProductVideo

        return ds.add(
            value,
            ProductVideo.objects.select_related('product'),
            query,
            words,
            fields=('title', 'url'),
            section='Videos',
            kind='video',
            icon='video',
            capability='catalog.write',
            label=lambda v: v.title or v.url,
            hint=lambda v: f'Video on {v.product.name}',
            url=lambda v: f'/dashboard/products/{v.product_id}/',
        )

    def contribute_storefront_blocks(self) -> list:
        return [
            StorefrontBlock(
                slot='pdp_above_long_description',
                template='product_videos/blocks/pdp_videos.html',
                priority=50,
                context_keys=['product'],
            ),
        ]
