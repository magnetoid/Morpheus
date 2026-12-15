"""Bulk CSV reorder — paste/upload SKU,qty rows to seed a cart in one click.

The killer feature for B2B reorders: a procurement clerk has a PO with
50 line items. Instead of clicking 50 PDPs, they paste/upload one CSV
and the entire cart materialises (with account-specific pricing
already resolved).

CSV shape (header optional, comma or tab delimited):
    sku,quantity
    BOOK-001,5
    BOOK-002,2

Returns a structured result:
    {
        'lines_added': int,
        'lines_failed': [{row, sku, qty, reason}],
        'cart_id': str,
        'subtotal_estimate': Money | None,
    }

Duplicate SKUs in one upload are summed, and a second upload adds to the lines
already in the cart.
"""

from __future__ import annotations

import csv
import io
import logging
from dataclasses import dataclass, field
from decimal import Decimal

logger = logging.getLogger('morpheus.b2b.bulk_order')

# Sanity cap — anything larger is almost certainly a paste error.
MAX_LINES = 500
#: Units of one product in one upload; more is a typing mistake.
MAX_QUANTITY = 100_000
# Skip blank lines + obvious header rows.
HEADER_TOKENS = {'sku', 'product', 'item', 'qty', 'quantity', 'amount'}


@dataclass(slots=True)
class BulkOrderResult:
    lines_added: int = 0
    lines_failed: list = field(default_factory=list)
    cart_id: str = ''
    subtotal_estimate: Decimal | None = None


def parse_csv(raw: str) -> list[tuple[int, str, int]]:
    """Parse the textarea / file content into [(row_number, sku, qty), ...].

    Returns rows in input order. Blank lines and the first row if it
    looks like a header are dropped silently.
    """
    if not raw:
        return []
    text = raw.strip()
    if not text:
        return []

    # Detect delimiter — tab if any tabs, else comma. Quoted-comma CSV
    # is handled correctly by csv.reader either way.
    delimiter = '\t' if '\t' in text.splitlines()[0] else ','
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        return []

    # Skip header if the first row contains any HEADER_TOKENS.
    first_cells = {c.strip().lower() for c in rows[0]}
    start_idx = 1 if first_cells & HEADER_TOKENS else 0

    out: list[tuple[int, str, int]] = []
    for offset, row in enumerate(rows[start_idx:], start=1):
        if not row:
            continue
        # Tolerate trailing empty cells.
        cells = [c.strip() for c in row if c.strip() != '']
        if not cells:
            continue
        if len(cells) < 2:
            out.append((offset, cells[0] if cells else '', -1))
            continue
        sku = cells[0]
        try:
            qty = int(cells[1])
        except (TypeError, ValueError):
            qty = -1
        out.append((offset, sku, qty))
        if len(out) >= MAX_LINES:
            break
    return out


def apply_to_cart(
    *, cart, parsed_rows: list[tuple[int, str, int]], connection_country: str = ''
) -> BulkOrderResult:
    """Add parsed rows to ``cart`` the way a product page does.

    ``CartService.add_item`` decides every line: what is for sale, what is in stock,
    where it may be sold and what this customer pays. A row it refuses is reported
    with the reason and the others are still added.
    """
    from plugins.installed.catalog.models import Product, ProductVariant  # noqa: PLC0415
    from plugins.installed.catalog.variants import has_only_default_variant  # noqa: PLC0415
    from plugins.installed.orders.services import CartService  # noqa: PLC0415

    result = BulkOrderResult(cart_id=str(cart.id))

    def refuse(row, sku, qty, reason):
        result.lines_failed.append({'row': row, 'sku': sku, 'qty': qty, 'reason': reason})

    # A SKU listed twice is one line; it is reported under its first row.
    merged: dict[str, list[int]] = {}
    for row, sku, qty in parsed_rows:
        if not sku:
            refuse(row, '', qty, 'empty SKU')
        elif qty <= 0:
            refuse(row, sku, qty, 'invalid quantity')
        elif sku in merged:
            merged[sku][1] += qty
        else:
            merged[sku] = [row, qty]

    editions = {
        v.sku: v for v in ProductVariant.objects.filter(sku__in=merged).select_related('product')
    }
    products = {p.sku: p for p in Product.objects.filter(sku__in=set(merged) - set(editions))}

    for sku, (row, qty) in merged.items():
        edition = editions.get(sku)
        product = edition.product if edition is not None else products.get(sku)
        if product is None:
            refuse(row, sku, qty, 'unknown SKU')
            continue
        if qty > MAX_QUANTITY:
            refuse(row, sku, qty, f'at most {MAX_QUANTITY} of one product')
            continue
        if edition is None and product.product_type == 'variable':
            choices = list(product.variants.all())
            if not has_only_default_variant(product, choices):
                refuse(row, sku, qty, 'comes in several editions: use the SKU of the edition')
                continue
        try:
            line = CartService.add_item(
                cart,
                str(product.pk),
                quantity=qty,
                variant_id=str(edition.pk) if edition is not None else None,
                connection_country=connection_country,
            )
        except ValueError as e:  # NotSoldInCountry is one too
            refuse(row, sku, qty, str(e))
            continue
        result.lines_added += 1
        result.subtotal_estimate = (
            result.subtotal_estimate or Decimal('0')
        ) + line.unit_price.amount * qty

    logger.info(
        'b2b.bulk_order: cart %s lines_added=%s failed=%s',
        cart.id,
        result.lines_added,
        len(result.lines_failed),
    )
    return result
