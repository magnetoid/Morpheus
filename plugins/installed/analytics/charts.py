"""A line chart's geometry, worked out on the server: the page draws it with no library."""

from __future__ import annotations

import math


def _scale(top: float) -> tuple[float, int]:
    """``(step, steps)`` of a scale from 0 that holds ``top``, on round numbers."""
    rough = max(top, 1) / 4
    size = 10 ** math.floor(math.log10(rough))
    step = next(size * n for n in (1, 2, 5, 10) if size * n >= rough)
    step = max(step, 1)
    return step, math.ceil(max(top, 1) / step)


def line_chart(points: list[dict], text) -> dict | None:
    """What ``analytics/_chart.html`` draws, or None when both lines are flat at 0.

    ``points``: ``{'label', 'value', 'before_label', 'before'}``; ``text`` writes a value.
    Positions are per cent as text, so no page's language can put a comma in one.
    """
    top = max((max(p['value'], p['before']) for p in points), default=0)
    if top <= 0:
        return None
    step, steps = _scale(float(top))
    ceiling = step * steps
    last = max(len(points) - 1, 1)

    def line(key: str) -> str:
        return ' '.join(
            f'{i / last * 100:.2f},{100 - max(float(p[key]), 0) / ceiling * 100:.2f}'
            for i, p in enumerate(points)
        )

    # About six dates along the bottom, counted back from the newest.
    every = max(1, math.ceil(len(points) / 6))
    return {
        'line': line('value'),
        'area': f'0,100 {line("value")} 100,100',
        'before': line('before'),
        'ticks': [
            {'label': text(step * n), 'bottom': f'{n / steps * 100:.2f}'} for n in range(steps + 1)
        ],
        'dates': [
            {'label': p['label'], 'left': f'{i / last * 100:.2f}'}
            for i, p in enumerate(points)
            if (len(points) - 1 - i) % every == 0
        ],
        'points': [
            {
                'label': p['label'],
                'value': text(p['value']),
                'beforeLabel': p['before_label'],
                'before': text(p['before']),
                'y': round(max(float(p['value']), 0) / ceiling * 100, 2),
            }
            for p in points
        ],
    }
