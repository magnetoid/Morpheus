"""A product's specifications: its metafields in the ``specs`` namespace.

The merchant names them (pressure, type, seats, size, weight…) and they are shown
in the order they were added: a table on the product page (the
``pdp_above_long_description`` block) and the first two on a product card
(PRODUCT_CARD_META). A row's description is its label, else its key in words.
Inside a request each product is read once.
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


def _rows():
    from plugins.installed.metafields.models import Metafield

    # By name, so this app imports nothing from the catalog.
    return Metafield.objects.filter(
        namespace=NAMESPACE,
        content_type__app_label='catalog',
        content_type__model='product',
    )


def _read(pk: str) -> list[dict]:
    rows = _rows().filter(object_id=pk).order_by('created_at', 'key')
    return [{'label': _label(row), 'value': row.value} for row in rows if (row.value or '').strip()]


def _memo(request) -> dict | None:
    """This request's specifications, ``{'__none__': True}`` when the store has none.
    A store that gives no product specifications pays one query per page, however
    many cards the page shows."""
    if request is None:
        return None
    memo = getattr(request, '_morph_specs', None)
    if memo is None:
        memo = {} if _rows().exists() else {'__none__': True}
        with contextlib.suppress(AttributeError):
            request._morph_specs = memo
    return memo


def product_specs(product) -> list[dict]:
    """``[{'label', 'value'}, …]`` for a product (a model, a GraphQL dict or a pk).
    Each product is read once per request (a page and its card may both ask)."""
    from core.errors.context import current_request
    from plugins.registry import app_registry

    pk = _pk(product)
    if not pk or not app_registry.is_active('metafields'):
        return []
    try:
        memo = _memo(current_request.get(None))
        if memo is None:
            return _read(pk)
        if memo.get('__none__'):
            return []
        if pk not in memo:
            memo[pk] = _read(pk)
        return list(memo[pk])
    except Exception:  # noqa: BLE001 — a product page never breaks on its specs
        logger.exception('specs: could not read them')
        return []


def on_card_meta(value, product=None, **kwargs):
    """PRODUCT_CARD_META: the first two specifications."""
    specs = product_specs(product)[:CARD_SPECS]
    if specs and isinstance(value, dict):
        value = {**value, 'specs': specs}
    return value
