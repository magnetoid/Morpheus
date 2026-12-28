"""What a product page shows from a product's metafields.

``specs`` is its specifications: the merchant names them (pressure, type, seats, size,
weight…) and they are shown in the order they were added: a table on the product page
(the ``pdp_above_long_description`` block) and the first two on a product card
(PRODUCT_CARD_META). A row's description is its label, else its key in words.
``box`` lists what comes with it and ``needs`` what it needs where it goes (space, power,
floor); both stand under the table. Two settings add the first few specifications beside
the price (``key_specs``) and a comparison with products of the same category
(``compare_products``). Inside a request each product is read once.
"""

from __future__ import annotations

import contextlib
import logging

logger = logging.getLogger('morpheus.metafields')

NAMESPACE = 'specs'
# The namespaces a page may show. Any other holds an app's or the merchant's own notes.
PAGE_LISTS = (NAMESPACE, 'box', 'needs')
CARD_SPECS = 2
MAX_KEY_SPECS = 6
MAX_COMPARED = 4
COMPARED_ROWS = 10
MAX_ROWS = 40
# How many products of the category are looked at to find the closest ones to compare.
CANDIDATES = 24


def _pk(product) -> str:
    if product is None:
        return ''
    if isinstance(product, dict):
        return str(product.get('_id') or product.get('id') or '')
    if isinstance(product, str):
        return product
    return str(getattr(product, 'pk', '') or '')


def _label(row) -> str:
    label = (row.description or '').strip()
    if label or row.namespace == 'box':  # a thing in the box is its own name
        return label
    return row.key.replace('_', ' ').strip().capitalize()


def _rows():
    from plugins.installed.metafields.models import Metafield

    # By name, so this app imports nothing from the catalog.
    return Metafield.objects.filter(
        namespace__in=PAGE_LISTS,
        content_type__app_label='catalog',
        content_type__model='product',
    )


def _read_many(pks: list[str]) -> dict[str, dict[str, list[dict]]]:
    """``{pk: {namespace: [{'label', 'value'}, …]}}`` in one query."""
    out: dict[str, dict[str, list[dict]]] = {pk: {} for pk in pks}
    for row in _rows().filter(object_id__in=pks).order_by('created_at', 'key'):
        if (row.value or '').strip():
            out[row.object_id].setdefault(row.namespace, []).append(
                {'label': _label(row), 'value': row.value}
            )
    return out


def _memo(request) -> dict | None:
    """This request's lists by product, ``{'__none__': True}`` when the store has none.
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


def product_rows(product, namespace: str = NAMESPACE) -> list[dict]:
    """``[{'label', 'value'}, …]`` of one list of a product (a model, a GraphQL dict or a
    pk). Each product is read once per request (a page and its card may both ask)."""
    from core.errors.context import current_request
    from plugins.registry import app_registry

    pk = _pk(product)
    if not pk or namespace not in PAGE_LISTS or not app_registry.is_active('metafields'):
        return []
    try:
        memo = _memo(current_request.get(None))
        if memo is None:
            return _read_many([pk])[pk].get(namespace, [])
        if memo.get('__none__'):
            return []
        if pk not in memo:
            memo.update(_read_many([pk]))
        return list(memo[pk].get(namespace, []))
    except Exception:  # noqa: BLE001 — a product page never breaks on its specs
        logger.exception('specs: could not read them')
        return []


class ListError(ValueError):
    """A list as sent cannot be shown; the message says what to change."""


def set_product_rows(product, namespace: str, rows) -> int:
    """Make ``rows`` the whole list of a product, in this order: ``[(label, value), …]``,
    or for ``box`` ``[value, …]``. The rows it had are replaced, so a list sent twice is
    the same list. Returns how many it holds now."""
    import re

    from django.db import transaction

    from plugins.installed.metafields.models import Metafield

    if namespace not in PAGE_LISTS:
        raise ListError(f'The lists are {", ".join(PAGE_LISTS)}.')
    if len(rows) > MAX_ROWS:
        raise ListError(f'A list holds at most {MAX_ROWS} rows.')
    clean, keys = [], set()
    for n, row in enumerate(rows, 1):
        label, value = ('', row) if isinstance(row, str) else row
        label, value = str(label or '').strip(), str(value or '').strip()
        if not value:
            raise ListError(f'Row {n} has no text.')
        if not label and namespace != 'box':
            raise ListError(f'Row {n} needs a label.')
        if len(label) > 200:
            raise ListError(f'The label of row {n} is longer than 200 characters.')
        key = re.sub(r'\W+', '_', label.casefold()).strip('_')[:80] or f'row_{n}'
        if key in keys:
            raise ListError(f'"{label or value}" is in the list twice.')
        keys.add(key)
        clean.append((key, label, value))
    with transaction.atomic():
        _rows().filter(namespace=namespace, object_id=str(product.pk)).delete()
        for key, label, value in clean:  # one at a time: the page shows them by age
            row = Metafield.objects.set(product, namespace=namespace, key=key, value=value)
            if label:
                row.description = label
                row.save(update_fields=['description'])
    return len(clean)


def product_specs(product) -> list[dict]:
    return product_rows(product, NAMESPACE)


def _setting(key: str, most: int) -> int:
    from plugins.registry import app_registry

    app = app_registry.get('metafields')
    try:
        return min(most, max(0, int(app.get_config_value(key, 0) or 0))) if app else 0
    except (TypeError, ValueError):
        return 0


def key_specs(product) -> list[dict]:
    """The first specifications, as many as the merchant shows beside the price."""
    count = _setting('key_specs', MAX_KEY_SPECS)
    return product_specs(product)[:count] if count else []


def _alike(one: dict, other: dict) -> bool:
    shared = len(one.keys() & other.keys())
    return shared > 0 and shared * 2 >= min(len(one), len(other))


def comparison(product) -> dict | None:
    """This product beside the ones of its category closest to it in price:
    ``{'products': [Product, …], 'rows': [{'label', 'values'}, …]}``, this product first.
    Only a product of the same kind is one: it shares half of the specifications of
    whichever of the two states fewer, so a mat is not compared with its cover. None while
    the setting is 0, or when there is no such product."""
    from django.apps import apps
    from django.db.models import Case, DecimalField, ExpressionWrapper, F, Min, Q, Value, When
    from django.db.models.functions import Abs, Coalesce

    from core.i18n.services import overlay_translation
    from plugins.registry import app_registry

    limit = _setting('compare_products', MAX_COMPARED)
    pk = _pk(product)
    if not limit or not pk or not app_registry.is_active('metafields'):
        return None
    try:
        Product = apps.get_model('catalog', 'Product')
        this = Product.objects.filter(pk=pk).prefetch_related('variants').first()
        if this is None or this.category_id is None:
            return None
        own = this.display_price
        # A variable product holds 0 itself: it costs what its cheapest variant does.
        cheapest = Min('variants__price', filter=Q(variants__is_active=True, variants__price__gt=0))
        shown = Case(
            When(product_type='variable', then=Coalesce(cheapest, F('price'))),
            default=F('price'),
            output_field=DecimalField(),
        )
        away = ExpressionWrapper(shown - Value(own.amount), output_field=DecimalField())
        order = [
            str(other)
            for other in Product.objects.shoppable()
            .filter(category_id=this.category_id, price_currency=str(this.price_currency))
            .exclude(pk=pk)
            .annotate(away=Abs(away))
            .order_by('away', 'pk')
            .values_list('pk', flat=True)[:CANDIDATES]
        ]
        lists = _read_many([pk, *order])
        specs = {
            key: {r['label'].casefold(): r for r in lists[key].get(NAMESPACE, [])} for key in lists
        }
        chosen = [key for key in order if _alike(specs[key], specs[pk])][:limit]
        if not chosen:
            return None
        found = Product.objects.filter(pk__in=[pk, *chosen])
        found = found.prefetch_related('images', 'variants')
        found = {str(row.pk): row for row in found}
        others = sorted((found[key] for key in chosen), key=lambda row: row.display_price)
        shown = overlay_translation([found[pk], *others])
    except Exception:  # noqa: BLE001 — a product page never breaks on its comparison
        logger.exception('specs: could not compare the products')
        return None
    columns = [specs[str(row.pk)] for row in shown]
    rows = [
        {'label': row['label'], 'values': [(c.get(key) or {}).get('value', '') for c in columns]}
        for key, row in columns[0].items()
        if any(key in column for column in columns[1:])
    ]
    return {'products': shown, 'rows': rows[:COMPARED_ROWS]}


def on_card_meta(value, product=None, **kwargs):
    """PRODUCT_CARD_META: the first two specifications."""
    specs = product_specs(product)[:CARD_SPECS]
    if specs and isinstance(value, dict):
        value = {**value, 'specs': specs}
    return value
