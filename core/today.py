"""What waits for the merchant today: one list, filled by the app that owns each count.

``collect()`` fires DASHBOARD_TODAY. Each owner appends ``item(...)`` with how many
wait and the address of the list that shows exactly those, and nothing while none
do. The dashboard's home page and Linda's ``store.today`` read this list, so the
two cannot disagree, and a switched-off app's rows leave with it (the bus skips
inactive owners).
"""

from __future__ import annotations

import logging

logger = logging.getLogger('morpheus.today')

#: How soon a row matters, soonest first.
TONES = ('danger', 'warn', 'info')


def item(  # noqa: PLR0913
    key: str,
    label: str,
    count: int,
    url: str,
    *,
    capability: str,
    tone: str = 'info',
    hint: str = '',
    icon: str = 'inbox',
    action: str = '',
) -> dict:
    """One row. ``label`` reads after the count ("3" "orders to ship"). ``action``
    names the button of a row that is the day's main job ("Ship orders"); the row
    still opens ``url``. The home page draws the count, not ``icon`` (v0.246.0);
    Linda's ``store.today`` still hands it on."""
    return {
        'key': key,
        'label': label,
        'count': int(count),
        'url': url,
        'capability': capability,
        'tone': tone if tone in TONES else 'info',
        'hint': hint,
        'icon': icon,
        'action': action,
    }


def plural(count: int, one: str, many: str) -> str:
    return one if count == 1 else many


def collect(user=None, *, scopes=None) -> list[dict]:
    """Every row that waits, the most pressing first, each key once; only those
    ``user`` may open while the store enforces roles. ``scopes`` is what an agent's
    turn or token holds, and then decides alone: an external agent runs as a shared
    service user whose role says nothing about its token."""
    from core.authz import viewer
    from core.hooks import MorpheusEvents, hook_registry

    rows = hook_registry.filter(MorpheusEvents.DASHBOARD_TODAY, [])
    if scopes is not None:
        held = set(scopes)

        def can(capability: str) -> bool:
            return '*' in held or capability in held
    else:
        can = viewer(user) if user is not None else (lambda capability: True)
    out, seen = [], set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not row.get('key') or not row.get('url'):
            continue
        if not row.get('count') or row['key'] in seen:
            continue
        if not can(row.get('capability') or 'system.read'):
            continue
        seen.add(row['key'])
        out.append(row)
    out.sort(key=lambda r: TONES.index(r['tone']) if r.get('tone') in TONES else len(TONES))
    return out
