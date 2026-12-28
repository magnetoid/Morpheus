"""3D view: shoppers turn a product and, on a phone, see it in their own room.

A product carries one ``.glb`` file (``glb.py`` checks and stores it). Its page then shows a
"View in 3D" button under the photos; the viewer (Google's model-viewer, kept in this app's
static files) is fetched only when a shopper presses it, so a page costs nothing more until
then. A phone's "See it in your room" shows the model at the size it was drawn in: a .glb is
measured in metres.
"""

from __future__ import annotations

import mimetypes

from morpheus.app import Plugin, SettingsPanel, StorefrontBlock
from morpheus.core import MorpheusEvents


class Media3dPlugin(Plugin):
    name = 'media_3d'
    label = '3D view'
    version = '1.1.0'
    description = (
        "A product's 3D model on its page: shoppers turn it, zoom in and, on a phone, see it "
        'in their own room at its real size.'
    )
    has_models = True
    requires = ['catalog']
    # Every product page reads the settings; each worker picks up a save.
    config_fresh_s = 10.0

    def ready(self) -> None:
        # Python's type table has no .glb, and /media/ would send it as unknown bytes.
        mimetypes.add_type('model/gltf-binary', '.glb')
        from plugins.installed.media_3d import signals  # noqa: F401, PLC0415

        self.register_hook(MorpheusEvents.PRODUCT_FORM_CARDS, self.on_product_form_cards)
        self.register_hook(MorpheusEvents.PRODUCT_FORM_SAVED, self.on_product_form_saved)
        self.register_hook(MorpheusEvents.PRODUCT_DUPLICATED, self.on_product_duplicated)

    def on_product_form_cards(self, value, product=None, **kwargs):
        from plugins.installed.media_3d import glb  # noqa: PLC0415

        asset = glb.of(product) if product is not None else None
        value.append(
            {
                'template': 'media_3d/dashboard/_model_card.html',
                'context': {
                    'asset': asset,
                    'file_name': asset.glb_file.name.rpartition('/')[2] if asset else '',
                    'max_mb': glb.max_mb(),
                },
                'order': 12,
            }
        )
        return value

    def on_product_form_saved(self, product=None, post=None, files=None, request=None, **kwargs):
        """A chosen file becomes the model; the card's X takes the model away."""
        from plugins.installed.media_3d import glb  # noqa: PLC0415

        if product is None or post is None:
            return
        upload = files.get('model_3d') if files else None
        if upload is None:
            if post.get('model_3d-clear'):
                glb.remove(product)
            return
        try:
            if upload.size > glb.max_mb() * 1024 * 1024:
                raise glb.ModelError(f'The 3D model is over {glb.max_mb()} MB.')
            glb.save(product, upload.read())
        except glb.ModelError as e:
            if request is not None:
                from django.contrib import messages  # noqa: PLC0415

                messages.error(request, f'{e} The rest of the product was saved.')

    def on_product_duplicated(self, source=None, product=None, **kwargs):
        """PRODUCT_DUPLICATED: the copy gets a file of its own."""
        from plugins.installed.media_3d import glb  # noqa: PLC0415

        asset = glb.of(source)
        if asset is None:
            return
        with asset.glb_file.open('rb') as file:
            data = file.read()
        glb.save(product, data)

    def contribute_agent_tools(self) -> list:
        from plugins.installed.media_3d.agent_tools import (  # noqa: PLC0415
            products_3d_models_tool,
            products_set_3d_model_tool,
        )

        return [products_3d_models_tool, products_set_3d_model_tool]

    def contribute_storefront_blocks(self) -> list:
        return [
            StorefrontBlock(
                slot='pdp_below_gallery',
                template='media_3d/blocks/viewer.html',
                priority=10,
                context_keys=['product'],
            ),
        ]

    def contribute_settings_panel(self) -> SettingsPanel:
        return SettingsPanel(
            label='3D view',
            description='The 3D view on product pages.',
            category='storefront',
            schema=self.get_config_schema(),
        )

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'in_room': {
                    'type': 'boolean',
                    'default': True,
                    'title': 'See it in your room',
                    'description': (
                        'On a phone, the 3D view can place the product in the room through the '
                        'camera, at the size the model was drawn in.'
                    ),
                },
                'viewer_note': {
                    'type': 'string',
                    'default': '',
                    'maxLength': 200,
                    'title': 'Note under the 3D view',
                    'description': (
                        'Say what the models are, for example "A simplified model drawn to the '
                        'maker\'s outside size. Colours and details can differ."'
                    ),
                },
                'max_glb_size_mb': {
                    'type': 'integer',
                    'minimum': 1,
                    'maximum': 100,
                    'default': 12,
                    'title': 'Largest 3D model file (MB)',
                    'description': 'A larger file is refused. Under 5 MB opens well on a phone.',
                },
            },
        }
