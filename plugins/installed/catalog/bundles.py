"""What a bundle holds, and the stock it counts (v0.232.0).

A bundle (``product_type='bundle'``) sells at its own price. Its contents are
``BundleComponent`` rows, written only by ``set_components`` (the product
editor's card and Linda's ``products.set_bundle``). Inventory reads
``stock_lines`` when it holds, sells and restocks an order line, so one bundle
line takes each component's units. A bundle with no contents is sold as itself.
"""

from __future__ import annotations

from django.db import transaction

MAX_LINES = 20
MAX_QUANTITY = 99


class BundleError(ValueError):
    """What the merchant asked a bundle to hold cannot be held; says why."""


def is_bundle(product) -> bool:
    return getattr(product, 'product_type', '') == 'bundle'


def components(product) -> list:
    """The bundle's lines, in order; [] for anything else."""
    if not is_bundle(product) or not getattr(product, 'pk', None):
        return []
    from plugins.installed.catalog.models import BundleComponent  # noqa: PLC0415

    return list(BundleComponent.objects.filter(bundle=product).select_related('product', 'variant'))


def _resolve(code: str):
    """(product, variant) for a variant SKU, a product SKU or a product slug."""
    from plugins.installed.catalog.models import Product, ProductVariant  # noqa: PLC0415

    code = (code or '').strip()
    if not code:
        raise BundleError('A line names no product.')
    variant = ProductVariant.objects.select_related('product').filter(sku=code).first()
    if variant is None:
        variant = ProductVariant.objects.select_related('product').filter(sku__iexact=code).first()
    if variant is not None and variant.product.sku != variant.sku:
        return variant.product, variant
    product = (
        Product.objects.filter(sku=code).first()
        or Product.objects.filter(sku__iexact=code).first()
        or Product.objects.filter(slug=code.lower()).first()
    )
    if product is None and variant is not None:
        product = variant.product
    if product is None:
        raise BundleError(f'No product has the SKU or address "{code}".')
    return product, None


def _quantity(raw) -> int:
    try:
        qty = int(str(raw).strip() or 1) if raw is not None else 1
    except ValueError as e:
        raise BundleError(f'"{raw}" is not a number of units.') from e
    if not 1 <= qty <= MAX_QUANTITY:
        raise BundleError(f'Each line holds 1 to {MAX_QUANTITY} units.')
    return qty


def set_components(bundle, rows) -> list:
    """Make ``rows`` (``{'code', 'quantity'}`` each) what ``bundle`` holds,
    replacing what it held. All or nothing: a line that cannot be held raises
    ``BundleError`` and the bundle keeps its contents."""
    from plugins.installed.catalog.models import BundleComponent  # noqa: PLC0415
    from plugins.installed.catalog.variants import stock_variant  # noqa: PLC0415

    if not is_bundle(bundle):
        raise BundleError('Only a product of the type Bundle holds other products.')
    rows = [r for r in rows or [] if str(r.get('code') or '').strip()]
    if len(rows) > MAX_LINES:
        raise BundleError(f'A bundle holds at most {MAX_LINES} lines.')
    lines, seen = [], set()
    for row in rows:
        product, variant = _resolve(row.get('code'))
        if product.pk == bundle.pk:
            raise BundleError('A bundle cannot hold itself.')
        if is_bundle(product):
            raise BundleError(f'"{product.name}" is a bundle; a bundle cannot hold another.')
        if product.product_type == 'service':
            raise BundleError(f'"{product.name}" is a service, which a bundle cannot hold.')
        if variant is None and product.product_type == 'variable':
            raise BundleError(
                f'"{product.name}" comes in several forms; name one by its variant SKU.'
            )
        key = (product.pk, variant.pk if variant else None)
        if variant is None and stock_variant(product) is not None:
            key = (product.pk, stock_variant(product).pk)
        if key in seen:
            raise BundleError(f'"{product.name}" is listed twice; give one line its total.')
        seen.add(key)
        lines.append((product, variant, _quantity(row.get('quantity'))))
    with transaction.atomic():
        BundleComponent.objects.filter(bundle=bundle).delete()
        for position, (product, variant, qty) in enumerate(lines):
            BundleComponent.objects.create(
                bundle=bundle, product=product, variant=variant, quantity=qty, position=position
            )
    return components(bundle)


def stock_lines(product, variant, quantity: int) -> list:
    """The (variant, units) an order line of ``quantity`` takes from stock.

    A bundle with contents takes each component's variant (the one named, else
    the product's one stock variant) times its quantity; a component whose
    product counts no stock is left out. Anything else, an empty bundle too,
    takes its own variant. A product with tracking off takes nothing."""
    from plugins.installed.catalog.variants import stock_variant  # noqa: PLC0415

    if product is not None and getattr(product, 'track_inventory', True) is False:
        return []  # the merchant said not to count this one, bundle or not
    lines = components(product)
    if not lines:
        own = variant or stock_variant(product)
        return [(own, quantity)] if own is not None else []
    out = []
    for line in lines:
        if getattr(line.product, 'track_inventory', True) is False:
            continue
        target = line.variant or stock_variant(line.product)
        if target is not None:
            out.append((target, line.quantity * quantity))
    return out
