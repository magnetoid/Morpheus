"""The Products list's Stock column: units on hand, changed on the row itself
(PRODUCT_LIST_COLUMNS, ``quick-edit.js``). The write is ``InventoryService.set_quantity``,
the one the Stock page, the product's Stock card and Linda's ``inventory.set_stock`` use.

A product sold in one form and counted in one place has its number to change here. One sold
in sizes or counted in several warehouses shows the sum and links to the Stock page, where
each has its own box. A bundle counts what is in it, so its own number is never shown.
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


def _takes_a_count(product) -> bool:
    """Whether the list takes a first count for a product that has none: one that is
    counted, sold in one form, and is something on a shelf."""
    from plugins.installed.catalog.variants import UNSTOCKED_TYPES  # noqa: PLC0415
    from plugins.installed.inventory.stock_card import _stocked_variants  # noqa: PLC0415

    if not product.track_inventory or product.product_type in (*UNSTOCKED_TYPES, 'variable'):
        return False
    sold = [v for v in product.variants.all() if v.is_active]
    return not sold or (len(sold) == 1 and _stocked_variants(product) == sold)


def _one_number(product, rows) -> bool:
    """Whether the one stock row is the whole product's: with S and L not counted, M's
    number is not the shirt's."""
    from plugins.installed.inventory.stock_card import _stocked_variants  # noqa: PLC0415

    return len(rows) == 1 and [v.pk for v in _stocked_variants(product)] == [rows[0].variant_id]


def _filled_bundles(products) -> set:
    """The bundles among ``products`` with something in them: the shop counts that and
    never reads a row of their own, kept from before they were filled."""
    from plugins.installed.catalog.models import BundleComponent  # noqa: PLC0415

    bundles = [p.pk for p in products if p.product_type == 'bundle']
    if not bundles:
        return set()
    found = BundleComponent.objects.filter(bundle_id__in=bundles)
    return set(found.values_list('bundle_id', flat=True))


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
    One query for the whole page, and one more when it lists a bundle."""
    from plugins.installed.inventory.services import low_stock_threshold  # noqa: PLC0415

    filled = _filled_bundles(products)
    levels = _rows_of([p.pk for p in products if p.pk not in filled])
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
                editable=can_write and _one_number(p, rows),
            )
            if not _one_number(p, rows):
                cell['url'] = f'{STOCK_PAGE}?{urlencode({"q": p.sku or p.name})}'
        elif p.pk not in filled and _takes_a_count(p):
            cell.update(on_hand=None, editable=can_write)
        else:
            cell['uncounted'] = (
                'Counted by what is in it'
                if p.pk in filled
                else 'No stock is counted for this product'
            )
        if cell['editable']:
            cell['save'] = reverse('inventory_dashboard:quick_stock', args=[p.pk])
        any_counted = any_counted or 'uncounted' not in cell
        p.stock_cell = cell
    return any_counted


def _not_here(product, rows) -> str:
    """Why this product's stock is not one number on the list, '' when it is."""
    if _filled_bundles([product]):
        return 'A bundle counts what is in it. Set the stock of those products.'
    if rows and not _one_number(product, rows):
        return 'This product is counted per size or in several places. Set each on the Stock page.'
    if not rows and not _takes_a_count(product):
        return 'This product’s stock is not counted here. Look on its own page.'
    return ''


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
    with transaction.atomic():
        # Held until the count is written: two first counts would both find no stock row.
        product = get_object_or_404(Product.objects.select_for_update(of=('self',)), pk=product_id)
        rows = _rows_of([product.pk]).get(product.pk, [])
        if reason := _not_here(product, rows):
            return _refuse(reason)
        if rows:
            level = StockLevel.objects.select_for_update().get(pk=rows[0].pk)
            was, variant, warehouse = str(level.quantity), rows[0].variant, rows[0].warehouse
        else:
            was, variant = '', ensure_stock_variant(product)
            warehouse = default_warehouse(create=True)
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
