"""How large the parcel holding some lines is, for carrier quotes and labels.

An estimate, not a packing plan: every unit lies flat on the last, and a stack that
grows taller than it is wide is split into two piles. Products without a size add
nothing; the store's default box (Shipping page) is then the least the parcel is.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

_CM = {'in': Decimal('2.54')}
SIDES = ('length', 'width', 'height')


def _sides(target, unit: str) -> tuple[Decimal, ...] | None:
    """The three sides in cm, longest first; None unless all three are set."""
    raw = [getattr(target, side, None) for side in SIDES]
    if not all(raw):
        return None
    factor = _CM.get(unit, Decimal(1))
    return tuple(sorted((Decimal(str(v)) * factor for v in raw), reverse=True))


def unit_size_cm(product, variant=None) -> tuple[Decimal, ...] | None:
    """One unit's size: the variant's own, else the product's (in the product's unit)."""
    unit = getattr(product, 'size_unit', 'cm') or 'cm'
    return _sides(variant, unit) or _sides(product, unit)


def default_box_cm(cfg: dict) -> tuple[Decimal, ...] | None:
    """The merchant's usual box, or None unless all three sides are set."""
    try:
        sides = [Decimal(str(cfg.get(f'default_parcel_{side}') or 0)) for side in SIDES]
    except InvalidOperation:
        return None
    if not all(s.is_finite() and s > 0 for s in sides):
        return None
    return tuple(sorted(sides, reverse=True))


def parcel_size_cm(lines, cfg: dict) -> tuple[Decimal, ...] | None:
    """Length, width and height in cm of a parcel of ``[(line, units)]``, longest
    first, or None when nothing says (the caller then sends what it always did)."""
    units, unsized = [], False
    for item, qty in lines:
        size = unit_size_cm(item.product, item.variant) if item.product else None
        if size is None:
            unsized = True
        else:
            units.append((size, qty))
    box = default_box_cm(cfg)
    if not units:
        return box
    length = max(size[0] for size, _ in units)
    width = max(size[1] for size, _ in units)
    thickest = max(size[2] for size, _ in units)
    height = sum((size[2] * qty for size, qty in units), Decimal('0'))
    # Two piles are at most half the stack plus half its thickest unit tall.
    while height > 2 * min(length, width) and (height + thickest) / 2 < height:
        height = (height + thickest) / 2
        if width <= length:
            width *= 2
        else:
            length *= 2
    sides = sorted((length, width, height), reverse=True)
    if unsized and box:
        sides = [max(a, b) for a, b in zip(sides, box, strict=True)]
    return tuple(sides)
