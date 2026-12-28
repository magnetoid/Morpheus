"""Checks a 3D model and keeps it with its product. Every door comes here: the product
editor's card and Linda's tools.

A ``.glb`` is one file: a 12-byte header (``glTF``, version 2, the file's length), then a JSON
part that lists what is in it, then the shapes themselves. The check reads the header and
the JSON part, so a renamed file, a cut-off upload or a model that keeps its pictures
elsewhere (every shopper's browser would then ask another site for them) is refused with
the reason before it is stored.
"""

from __future__ import annotations

import json
import struct

from django.core.files.base import ContentFile
from django.db import transaction

DEFAULT_MAX_MB = 12
_JSON_PART = 0x4E4F534A


class ModelError(Exception):
    """Why a file cannot be a product's 3D model, in words for the merchant."""


def _app():
    from plugins.registry import app_registry  # noqa: PLC0415

    return app_registry.get('media_3d')


def setting(key: str, default):
    app = _app()
    value = app.get_config_value(key, default) if app else default
    return default if value is None else value


def max_mb() -> int:
    try:
        return min(100, max(1, int(setting('max_glb_size_mb', DEFAULT_MAX_MB))))
    except (TypeError, ValueError):
        return DEFAULT_MAX_MB


def check(data: bytes) -> None:
    """Raise ModelError unless ``data`` is a whole, self-contained .glb file."""
    if len(data) > max_mb() * 1024 * 1024:
        raise ModelError(f'The 3D model is over {max_mb()} MB.')
    if len(data) < 20 or data[:4] != b'glTF':
        raise ModelError('The 3D model must be a .glb file.')
    version, length, part, kind = struct.unpack('<4I', data[4:20])
    if version != 2 or kind != _JSON_PART:
        raise ModelError('The 3D model must be a glTF 2.0 file (.glb).')
    if length != len(data) or 20 + part > len(data):
        raise ModelError('The 3D model is incomplete. Export it and upload it again.')
    try:
        parts = json.loads(data[20 : 20 + part])
        shapes = parts.get('meshes')
        outside = [
            entry
            for group in ('buffers', 'images')
            for entry in parts.get(group) or []
            if entry.get('uri') and not str(entry['uri']).startswith('data:')
        ]
    except (ValueError, AttributeError, TypeError) as e:
        raise ModelError('The 3D model could not be read. Export it again.') from e
    if not shapes:
        raise ModelError('The 3D model has no shapes in it.')
    if outside:
        raise ModelError(
            'The 3D model keeps its pictures in other files. Export it as one .glb file.'
        )


def _drop_file(asset) -> None:
    """Delete the stored file once the change is saved: a rollback keeps it."""
    name, storage = asset.glb_file.name, asset.glb_file.storage
    if name:
        transaction.on_commit(lambda: storage.delete(name))


def save(product, data: bytes):
    """Make ``data`` the product's 3D model, in place of the one it had."""
    from plugins.installed.media_3d.models import Asset3D  # noqa: PLC0415

    check(data)
    with transaction.atomic():
        asset, _ = Asset3D.objects.get_or_create(product=product)
        _drop_file(asset)
        asset.glb_size_bytes = len(data)
        asset.glb_file.save('model.glb', ContentFile(data), save=True)
    return asset


def remove(product) -> bool:
    """Take the product's 3D model away. Its file goes with the row (signals.py)."""
    from plugins.installed.media_3d.models import Asset3D  # noqa: PLC0415

    with transaction.atomic():
        return any(asset.delete() for asset in Asset3D.objects.filter(product=product))


def of(product):
    """The product's model row, or None. ``product`` is a Product or the product page's dict."""
    from plugins.installed.media_3d.models import Asset3D  # noqa: PLC0415

    if isinstance(product, dict):
        pk = product.get('_id') or product.get('id')
    else:
        pk = getattr(product, 'pk', None)
    if not pk:
        return None
    return Asset3D.objects.filter(product_id=pk).exclude(glb_file=None).exclude(glb_file='').first()
