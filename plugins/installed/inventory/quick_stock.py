"""The Products list's Stock column: units on hand, changed on the row itself
(PRODUCT_LIST_COLUMNS, ``quick-edit.js``). The write is ``InventoryService.set_quantity``,
the one the Stock page, the product's Stock card and Linda's ``inventory.set_stock`` use.

A product counted in one place has its number to change here. One counted per size or in
several warehouses shows the sum and links to the Stock page, where each has its own box.
"""

from __future__ import annotations

import re

from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.http import urlencode
from django.views.decorators.http import require_POST

from core.authz import require_capability

AGENT_TOOLS = {'quick_stock': 'inventory.set_stock'}

_WHOLE_NUMBER = re.compile(r'\d{1,9}')
STOCK_PAGE = '/dashboard/apps/inventory/stock/'


def _countable(product) -> bool:
    """Whether the list takes a first count for a product that has none: one that is
    counted, sold in one form, and is something on a shelf."""
    from plugins.installed.catalog.variants import UNSTOCKED_TYPES  # noqa: PLC0415

    return (
        product.track_inventory
        and product.product_type not in UNSTOCKED_TYPES
        and product.product_type not in ('variable', 'bundle')
    )


def _rows_of(product_ids) -> dict:
    """``{product_id: [StockLevel, …]}``: what the Stock page lists for each product,
    less the rows of a variant that is no longer sold."""
    from plugins.installed.inventory.services import stock_rows  # noqa: PLC0415

    out: dict = {}
    for level in stock_rows().filter(variant__product_id__in=product_ids, variant__is_active=True):
        out.setdefault(level.variant.product_id, []).append(level)
    return out


def annotate(products, *, can_write: bool) -> bool:
    """Set ``stock_cell`` on each product; True when the page has anything to count.
    One query for the whole page."""
    from plugins.installed.inventory.services import low_stock_threshold  # noqa: PLC0415

    levels = _rows_of([p.pk for p in products])
    low = low_stock_threshold()
    any_counted = False
    for p in products:
        rows = levels.get(p.pk, [])
        cell = {'editable': False, 'url': ''}
        if rows:
            on_hand = sum(r.quantity for r in rows)
            free = sum(r.free for r in rows)
            cell.update(
                on_hand=on_hand,
                held=sum(r.reserved_quantity for r in rows),
                tone='danger' if free <= 0 else 'warn' if free <= low else '',
                places=len(rows),
                editable=can_write and len(rows) == 1,
            )
            if len(rows) > 1:
                cell['url'] = f'{STOCK_PAGE}?{urlencode({"q": p.sku or p.name})}'
        elif _countable(p):
            cell.update(on_hand=None, editable=can_write)
        else:
            cell['uncounted'] = True
        if cell['editable']:
            cell['save'] = reverse('inventory_dashboard:quick_stock', args=[p.pk])
        any_counted = any_counted or 'uncounted' not in cell
        p.stock_cell = cell
    return any_counted


def _refuse(message: str, status: int = 400, **more) -> JsonResponse:
    return JsonResponse({'ok': False, 'error': message, **more}, status=status)


@staff_member_required
@require_capability('inventory.write')
@require_POST
def quick_stock(request, product_id):
    """Set the units on hand of a product counted in one place. ``was`` is the number the
    row showed: when it moved meanwhile (a sale, someone else) nothing is written and the
    row is told the number it has now."""
    from plugins.installed.catalog.models import Product  # noqa: PLC0415
    from plugins.installed.catalog.variants import ensure_stock_variant  # noqa: PLC0415
    from plugins.installed.inventory.models import StockLevel  # noqa: PLC0415
    from plugins.installed.inventory.services import (  # noqa: PLC0415
        InventoryService,
        default_warehouse,
    )

    raw = (request.POST.get('value') or '').strip()
    if not _WHOLE_NUMBER.fullmatch(raw):
        return _refuse('Enter the units on hand as a whole number, 0 or more.')
    product = get_object_or_404(Product, pk=product_id)
    with transaction.atomic():
        rows = _rows_of([product.pk]).get(product.pk, [])
        if len(rows) > 1:
            return _refuse('This product is counted in several places. Set each on the Stock page.')
        if rows:
            level = StockLevel.objects.select_for_update().get(pk=rows[0].pk)
            was, variant, warehouse = str(level.quantity), rows[0].variant, rows[0].warehouse
        elif _countable(product):
            was, variant = '', ensure_stock_variant(product)
            warehouse = default_warehouse(create=True)
        else:
            return _refuse('This product does not count stock.')
        if variant is None or warehouse is None:
            return _refuse('Enter this product’s stock on its own page.')
        if (request.POST.get('was') or '').strip() != was:
            return _refuse(
                f'The stock changed meanwhile: it is {was or "not counted"} now. '
                'Save again to use your number.',
                409,
                value=was,
                text=was or 'Add',
            )
        level = InventoryService.set_quantity(
            variant, warehouse, int(raw), reason='Set on the Products list', user=request.user
        )
    return JsonResponse(
        {
            'ok': True,
            'value': str(level.quantity),
            'text': str(level.quantity),
            'said': f'{product.name}: {level.quantity} on hand.',
        }
    )
