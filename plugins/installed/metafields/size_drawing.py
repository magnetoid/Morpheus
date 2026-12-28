"""A product's outside size drawn to scale, from the size its specifications state.

"Outside size: 185 × 122 × 165 cm" (length × width × height) becomes a side view beside a
person and, under it at the same scale, the view from above, so a buyer sees how much of a
room it takes. A small thing stands beside an A4 sheet of paper instead, and a flat one (a
mat, a pad) is drawn from above only, with the person or the sheet lying on it, or below it
when the thing is too small to lie on.

The coordinates are written here rather than in a template: a template localises a number
("42,5"), and an SVG cannot read that.
"""

from __future__ import annotations

import re

from django.utils.safestring import mark_safe

LABELS = ('outside size', 'size', 'dimensions')
_SIDE = r'(?<![\d.,])(\d+(?:[.,]\d{1,2})?)'
_SIZE = re.compile(rf'{_SIDE}\s*[×x]\s*{_SIDE}\s*[×x]\s*{_SIDE}\s*(mm|cm|m|in)\b', re.IGNORECASE)
_CM = {'mm': 0.1, 'cm': 1.0, 'm': 100.0, 'in': 2.54}

PERSON = (46.0, 175.0)
SHEET = (21.0, 29.7)
SMALL = 60  # cm: below this a person is too large to compare with
# A person 175 cm tall seen from the front, standing on 0,0.
_FIGURE = (
    '<circle cx="0" cy="-162.5" r="12"/><path d="M-15 -146h30a8 8 0 0 1 8 8v52a4 4 0 0 1-8 0v-46h-2'
    'v127a5 5 0 0 1-10 0v-71h-6v71a5 5 0 0 1-10 0v-127h-2v46a4 4 0 0 1-8 0v-52a8 8 0 0 1 8-8z"/>'
)


def read(specs: list[dict]) -> tuple[float, float, float] | None:
    """Length, width and height in centimetres from a product's specifications."""
    for label in LABELS:
        for spec in specs:
            found = _SIZE.search(spec['value']) if spec['label'].casefold() == label else None
            if found:
                *sides, unit = found.groups()
                size = [float(side.replace(',', '.')) * _CM[unit.lower()] for side in sides]
                return tuple(size) if all(0.5 <= side <= 2000 for side in size) else None
    return None


def _n(value: float) -> str:
    return f'{value:.2f}'.rstrip('0').rstrip('.')


def _cm(value: float) -> str:
    return f'{_n(round(value, 1)) if value < SMALL else round(value)} cm'


def _svg(width: float, height: float, body: str) -> str:
    return mark_safe(  # noqa: S308 — numbers and fixed markup only
        f'<svg viewBox="0 0 {_n(width)} {_n(height)}" aria-hidden="true" focusable="false">'
        f'{body}</svg>'
    )


def _line(x1, y1, x2, y2, stroke, opacity='.55') -> str:
    return (
        f'<line x1="{_n(x1)}" y1="{_n(y1)}" x2="{_n(x2)}" y2="{_n(y2)}" stroke="currentColor"'
        f' stroke-width="{_n(stroke)}" opacity="{opacity}"/>'
    )


def _item(x, y, width, height, text, across, up) -> str:
    """The product's outline with its two measures: below it and to its right."""
    round_, thin, tick = min(width, height) * 0.05, text * 0.08, text * 0.35
    below, right = y + height + text * 0.9, x + width + text * 0.9
    label = f'font-size="{_n(text)}" fill="currentColor"'
    return (
        f'<rect data-item x="{_n(x)}" y="{_n(y)}" width="{_n(width)}" height="{_n(height)}"'
        f' rx="{_n(round_)}" pathLength="1" fill="var(--size-item,#fff)" stroke="currentColor"'
        f' stroke-width="{_n(text * 0.14)}"/>'
        + _line(x, below, x + width, below, thin)
        + _line(x, below - tick, x, below + tick, thin)
        + _line(x + width, below - tick, x + width, below + tick, thin)
        + _line(right, y, right, y + height, thin)
        + _line(right - tick, y, right + tick, y, thin)
        + _line(right - tick, y + height, right + tick, y + height, thin)
        + f'<text x="{_n(x + width / 2)}" y="{_n(below + text * 1.25)}" text-anchor="middle"'
        f' {label}>{across}</text>'
        f'<text x="{_n(right + text * 0.6)}" y="{_n(y + height / 2 + text * 0.35)}"'
        f' {label}>{up}</text>'
    )


def _reference(small: bool, x: float, y: float) -> str:
    if small:
        width, height = SHEET
        shape = f'<rect x="0" y="{_n(-height)}" width="{_n(width)}" height="{_n(height)}"/>'
        return f'<g fill="currentColor" opacity=".16" transform="translate({_n(x)} {_n(y)})">{shape}</g>'
    x += PERSON[0] / 2
    return (
        f'<g fill="currentColor" opacity=".22" transform="translate({_n(x)} {_n(y)})">{_FIGURE}</g>'
    )


def _lying(small: bool, x: float, y: float) -> str:
    """The reference lying down, its middle at x, y."""
    width, height = SHEET if small else PERSON
    shape = (
        f'<rect x="{_n(-width / 2)}" y="{_n(-height)}" width="{_n(width)}" height="{_n(height)}"/>'
    )
    turn = f'translate({_n(x - height / 2)} {_n(y)}) rotate(90)'
    return (
        f'<g fill="currentColor" opacity=".18" transform="{turn}">{shape if small else _FIGURE}</g>'
    )


def draw(length: float, width: float, height: float) -> dict:
    """``{'side', 'top', 'reference', 'flat'}``: two SVGs at one scale, the first empty for a
    flat thing. ``reference`` is what stands beside it: a `person` or a `sheet`."""
    small = max(length, width, height) < SMALL
    flat = height <= 15 and height <= 0.12 * max(length, width)
    beside, tall = SHEET if small else PERSON
    before = 0.0 if flat else beside * 1.6
    fits = length >= tall and width >= beside
    along = max(length, tall) if flat else length
    # The text is a 28th of the picture's width, so it reads the same whatever the size.
    total = (before + along) / (1 - 6.6 / 28)
    text = total / 28
    x = text * 0.6 + before
    side = ''
    if not flat:
        floor = text * 0.6 + max(tall, height)
        side = _svg(
            total,
            floor + text * 2.6,
            _reference(small, text * 0.6, floor)
            + _line(0, floor, x + length + text * 0.5, floor, text * 0.08, '.35')
            + _item(x, floor - height, length, height, text, _cm(length), _cm(height)),
        )
    y = text * 0.6
    top = _item(x, y, length, width, text, _cm(length), _cm(width))
    deep = y + width + text * 2.6
    if flat and fits:
        top += _lying(small, x + length / 2, y + width / 2)
    elif flat:
        top += _lying(small, x + tall / 2, deep + beside / 2)
        deep += beside + text * 0.6
    return {
        'side': side,
        'top': _svg(total, deep, top),
        'reference': 'sheet' if small else 'person',
        'flat': flat,
    }


def size_drawing(product) -> dict | None:
    """What ``{% size_drawing product %}`` shows, None while the setting is off or no
    specification states three sides."""
    from plugins.installed.metafields.specs import product_specs
    from plugins.registry import app_registry

    app = app_registry.get('metafields')
    if app is None or app.get_config_value('size_drawing', False) is not True:
        return None
    size = read(product_specs(product))
    if size is None:
        return None
    small = max(size) < SMALL
    # A thin side of a large thing keeps its decimal, or a one centimetre mat is 0 inches.
    inches = ' × '.join(
        _n(round(side, 1 if small or side < 10 else 0)) for side in (s / 2.54 for s in size)
    )
    return {
        **draw(*size),
        'cm': ' × '.join(_cm(side)[:-3] for side in size) + ' cm',
        'inches': f'{inches} in',
    }
