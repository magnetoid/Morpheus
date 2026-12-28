"""metafields plugin manifest."""

from __future__ import annotations

import logging

from morpheus.app import DashboardPage, Plugin, SettingsPanel, StorefrontBlock
from morpheus.core import MorpheusEvents

logger = logging.getLogger('morpheus.metafields')


class MetafieldsPlugin(Plugin):
    name = 'metafields'
    label = 'Metafields'
    version = '0.1.0'
    description = (
        'Schema-less custom fields on any record — products, customers, '
        'orders, pages, anything. Same idea as Shopify metafields but '
        "works on every Morpheus model out of the box via Django's "
        'GenericForeignKey.'
    )
    has_models = True
    # The storefront reads two settings on every product page; each worker picks up a save.
    config_fresh_s = 10.0

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'key_specs': {
                    'type': 'integer',
                    'default': 0,
                    'minimum': 0,
                    'maximum': 6,
                    'title': 'Specifications beside the price',
                    'description': (
                        "How many of a product's first specifications stand beside its price. "
                        '0 shows none there; the table further down keeps them all.'
                    ),
                },
                'size_drawing': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Draw the size to scale',
                    'description': (
                        'Draws a product whose specifications hold an "Outside size" such as '
                        '185 × 122 × 165 cm (length, width, height) beside a person.'
                    ),
                },
                'compare_products': {
                    'type': 'integer',
                    'default': 0,
                    'minimum': 0,
                    'maximum': 4,
                    'title': 'Products to compare with',
                    'description': (
                        'A product page can set its specifications beside those of the closest '
                        'products in its category. 0 shows no comparison.'
                    ),
                },
            },
        }

    def contribute_settings_panel(self):
        return SettingsPanel(
            label='Specifications',
            description='What product pages show from the custom fields of a product.',
            schema=self.get_config_schema(),
            category='products',
        )

    def ready(self) -> None:
        self.register_hook(MorpheusEvents.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_hook(MorpheusEvents.PRODUCT_DUPLICATED, self.on_product_duplicated)
        self.register_hook(MorpheusEvents.PRODUCT_CARD_META, self.on_product_card_meta, priority=50)
        self.register_urls(
            'plugins.installed.metafields.urls',
            prefix='dashboard/metafields/',
            namespace='metafields',
        )

    def on_product_card_meta(self, value, product=None, **kwargs):
        from plugins.installed.metafields.specs import on_card_meta

        return on_card_meta(value, product=product, **kwargs)

    def contribute_storefront_blocks(self) -> list:
        # Each shows only what the product has: its specifications, what is in the box and
        # what it needs. The strip, the drawing and the comparison also wait for a setting.
        return [
            StorefrontBlock(
                slot='pdp_below_price',
                template='metafields/blocks/key_specs.html',
                priority=10,
                context_keys=['product'],
            ),
            StorefrontBlock(
                slot='pdp_above_long_description',
                template='metafields/blocks/size.html',
                priority=19,
                context_keys=['product'],
            ),
            StorefrontBlock(
                slot='pdp_above_long_description',
                template='metafields/blocks/lists.html',
                priority=21,
                context_keys=['product'],
            ),
            StorefrontBlock(
                slot='pdp_below_long_description',
                template='metafields/blocks/compare.html',
                priority=30,
                context_keys=['product'],
            ),
            StorefrontBlock(
                slot='pdp_above_long_description',
                template='metafields/blocks/specs.html',
                priority=20,
                context_keys=['product'],
            ),
        ]

    def on_product_duplicated(self, source=None, product=None, **kwargs):
        """PRODUCT_DUPLICATED: the copy takes the product's custom fields, an AI-written
        mark included (its text is copied too), but never its codes (an ISBN names one
        product) nor answers drawn from the original's reviews (`seo`).
        `book.isbn` is where ISBNs were kept before, and pages still read it."""
        from django.contrib.contenttypes.models import ContentType
        from django.db import transaction

        from plugins.installed.metafields.models import Metafield

        rows = (
            Metafield.objects.filter(
                content_type=ContentType.objects.get_for_model(type(source)),
                object_id=str(source.pk),
            )
            .exclude(namespace__in=('identifiers', 'seo'))
            .exclude(namespace='book', key='isbn')
            .order_by('created_at', 'key')  # a list is shown in the order it was written
        )
        with transaction.atomic():
            for row in rows:
                Metafield.objects.update_or_create(
                    content_type=row.content_type,
                    object_id=str(product.pk),
                    namespace=row.namespace,
                    key=row.key,
                    defaults={
                        'value': row.value,
                        'value_type': row.value_type,
                        'description': row.description,
                    },
                )

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Custom fields (by name or what they hold) in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.metafields.models import Metafield

        ds.create(
            value,
            words,
            'New custom field',
            '/dashboard/metafields/new/',
            capability='system.write',
        )
        return ds.add(
            value,
            Metafield.objects.select_related('content_type'),
            query,
            words,
            fields=('namespace', 'key', 'description'),
            text=('value',),
            section='Custom fields',
            kind='metafield',
            icon='braces',
            capability='system.write',
            label=lambda m: f'{m.namespace}.{m.key}',
            hint=lambda m: f'Custom field on a {m.content_type.name}',
            url=lambda m: f'/dashboard/metafields/{m.pk}/edit/',
        )

    def contribute_agent_tools(self) -> list:
        from plugins.installed.metafields.agent_tools import (  # noqa: PLC0415
            metafields_delete_tool,
            metafields_list_for_tool,
            metafields_set_product_list_tool,
            metafields_set_tool,
        )

        return [
            metafields_list_for_tool,
            metafields_set_tool,
            metafields_delete_tool,
            metafields_set_product_list_tool,
        ]

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                slug='index',
                label='Metafields',
                section='developer',
                icon='braces',
                view='plugins.installed.metafields.views.index',
                order=30,
                nav='settings',
                hint='Custom fields on products, customers and orders',
            ),
        ]
