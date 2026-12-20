"""A product's specifications: its metafields in the ``specs`` namespace.

The merchant names them (pressure, type, seats, size, weight…) and they are shown
in the order they were added: a table on the product page (the
``pdp_above_long_description`` block) and the first two on a product card
(PRODUCT_CARD_META). A row's description is its label, else its key in words.
Inside a request every product's specifications are read once, since a listing
asks for each of its cards.
"""

from __future__ import annotations

import contextlib
import logging

logger = logging.getLogger('morpheus.metafields')

NAMESPACE = 'specs'
CARD_SPECS = 2


def _pk(product) -> str:
    if product is None:
        return ''
    if isinstance(product, dict):
        return str(product.get('_id') or product.get('id') or '')
    if isinstance(product, str):
        return product
    return str(getattr(product, 'pk', '') or '')


def _label(row) -> str:
    return (row.description or '').strip() or row.key.replace('_', ' ').strip().capitalize()


def _all_specs() -> dict[str, list[dict]]:
    from plugins.installed.metafields.models import Metafield

    # By name, so this app imports nothing from the catalog.
    rows = Metafield.objects.filter(
        namespace=NAMESPACE,
        content_type__app_label='catalog',
        content_type__model='product',
    ).order_by('created_at', 'key')
    out: dict[str, list[dict]] = {}
    for row in rows:
        if (row.value or '').strip():
            out.setdefault(row.object_id, []).append({'label': _label(row), 'value': row.value})
    return out


def product_specs(product) -> list[dict]:
    """``[{'label', 'value'}, …]`` for a product (a model, a GraphQL dict or a pk)."""
    pk = _pk(product)
    if not pk:
        return []
    from core.errors.context import current_request
    from plugins.registry import app_registry

    if not app_registry.is_active('metafields'):
        return []

    request = current_request.get(None)
    specs = getattr(request, '_morph_specs', None) if request is not None else None
    if specs is None:
        try:
            specs = _all_specs()
        except Exception:  # noqa: BLE001 — a product page never breaks on its specs
            logger.exception('specs: could not read them')
            return []
        if request is not None:
            with contextlib.suppress(AttributeError):
                request._morph_specs = specs
    return list(specs.get(pk, []))


def on_card_meta(value, product=None, **kwargs):
    """PRODUCT_CARD_META: the first two specifications."""
    specs = product_specs(product)[:CARD_SPECS]
    if specs and isinstance(value, dict):
        value = {**value, 'specs': specs}
    return value
