"""Linda's tools for product 3D models."""

from __future__ import annotations

import base64
import binascii

from morpheus.core import ToolError, ToolResult, tool

#: The largest model a call may carry in itself; a larger one comes by address. base64 makes
#: it a third longer, and Django refuses a request over DATA_UPLOAD_MAX_MEMORY_SIZE (2.5 MB).
_MAX_INLINE_MB = 1.8


@tool(
    name='products.3d_models',
    description=(
        "Which products have a 3D model, and each file's address and size. "
        'Pass `slug` for one product.'
    ),
    scopes=['catalog.read'],
    schema={
        'type': 'object',
        'properties': {
            'slug': {'type': 'string'},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50},
        },
    },
)
def products_3d_models_tool(*, slug: str = '', limit: int = 50) -> ToolResult:
    from plugins.installed.media_3d.models import Asset3D

    rows = Asset3D.objects.exclude(glb_file=None).exclude(glb_file='').select_related('product')
    if slug:
        rows = rows.filter(product__slug=slug)
    found = [
        {
            'slug': row.product.slug,
            'name': row.product.name,
            'file': row.glb_file.url,
            'kb': round(row.glb_size_bytes / 1024),
            'updated_at': row.updated_at.isoformat(),
        }
        for row in rows.order_by('product__name')[: max(1, min(200, limit))]
    ]
    return ToolResult(
        output={'count': rows.count(), 'models': found}, display=f'{len(found)} 3D model(s)'
    )


@tool(
    name='products.set_3d_model',
    description=(
        "Give a product its 3D model, shown on the product's page. The file is one .glb (glTF 2.0) "
        'drawn in metres, so a phone shows it in the room at its real size. Pass its public '
        'https address as `url`, or the file itself as `data_base64`. It replaces the model the '
        'product had; `remove` true takes it away. Name the product by `id`, `sku` or `slug`.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'id': {'type': 'string'},
            'sku': {'type': 'string'},
            'slug': {'type': 'string'},
            'url': {'type': 'string'},
            'data_base64': {
                'type': 'string',
                'description': f'A file up to {_MAX_INLINE_MB} MB; a larger one by `url`.',
            },
            'remove': {'type': 'boolean'},
        },
    },
)
def products_set_3d_model_tool(
    *,
    id: str = '',
    sku: str = '',
    slug: str = '',
    url: str = '',
    data_base64: str = '',
    remove: bool = False,
) -> ToolResult:
    from django.apps import apps
    from django.core.exceptions import ValidationError

    from plugins.installed.media_3d import glb

    Product = apps.get_model('catalog', 'Product')
    product = None
    for field, value in (('pk', id), ('sku', sku), ('slug', slug)):
        if value and product is None:
            try:
                product = Product.objects.filter(**{field: value}).first()
            except ValidationError:  # an id that is no UUID
                product = None
    if product is None:
        raise ToolError('product not found: pass id, sku, or slug')
    if sum(map(bool, (url, data_base64, remove))) != 1:
        raise ToolError('pass exactly one of url, data_base64 or remove')
    if remove:
        had = glb.remove(product)
        return ToolResult(
            output={'slug': product.slug, 'removed': had},
            display=f'{product.name}: ' + ('3D model removed' if had else 'it had no 3D model'),
        )
    try:
        asset = glb.save(product, _fetch(url) if url else _decode(data_base64))
    except glb.ModelError as e:
        raise ToolError(str(e)) from None
    return ToolResult(
        output={
            'slug': product.slug,
            'file': asset.glb_file.url,
            'kb': round(asset.glb_size_bytes / 1024),
        },
        display=f'{product.name}: 3D model saved',
    )


def _decode(text: str) -> bytes:
    if len(text) > _MAX_INLINE_MB * 1024 * 1024 * 4 / 3:
        raise ToolError(f'data_base64 holds over {_MAX_INLINE_MB} MB; pass a url instead')
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise ToolError('data_base64 is not valid base64') from None


def _fetch(url: str) -> bytes:
    import requests

    from core.net import UnsafeUrlError, outbound_request
    from plugins.installed.media_3d import glb

    most, data = glb.max_mb() * 1024 * 1024, bytearray()
    try:
        with outbound_request('get', url, max_redirects=3, stream=True, timeout=20) as answer:
            answer.raise_for_status()
            for piece in answer.iter_content(64 * 1024):
                data += piece
                if len(data) > most:
                    raise ToolError(f'the 3D model is over {glb.max_mb()} MB')
    except UnsafeUrlError as e:
        raise ToolError(str(e)) from None
    except requests.RequestException as e:
        raise ToolError(f'the file could not be fetched: {type(e).__name__}') from None
    return bytes(data)
