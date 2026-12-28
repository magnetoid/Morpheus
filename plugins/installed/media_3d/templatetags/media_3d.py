from __future__ import annotations

from django import template

from plugins.installed.media_3d import glb

register = template.Library()


@register.simple_tag
def product_3d(product) -> dict | None:
    """``{% product_3d product as model %}``: what the viewer needs, or None without a model."""
    asset = glb.of(product)
    if asset is None:
        return None
    return {
        'url': asset.glb_file.url,
        'in_room': bool(glb.setting('in_room', True)),
        'note': str(glb.setting('viewer_note', '') or '').strip(),
    }
