"""The store's facts for agents: one list, filled by the app that owns each fact.

``collect()`` fires STORE_FACTS. Each owner appends ``{'key', 'label', 'value'}``
from its own settings: returns_portal the return window, shipping where it ships
and how long it takes, payments the methods a shopper is offered, orders whether a
guest can check out. An owner adds nothing while its source is empty, so a store
never publishes a default as its policy, and a switched-off app's fact leaves with
it (the bus skips inactive owners). llms.txt, agents.md and Linda's ``store.facts``
read this list, so the three cannot disagree.
"""

from __future__ import annotations

import logging

logger = logging.getLogger('morpheus.store_facts')


def fact(key: str, label: str, value) -> dict:
    return {'key': key, 'label': label, 'value': str(value)}


def _own_facts() -> list[dict]:
    from core.models import StoreSettings

    row = StoreSettings.objects.first()
    if row is None:
        return []
    out = []
    if (row.contact_email or '').strip():
        out.append(fact('contact_email', 'Contact email', row.contact_email.strip()))
    if (row.support_phone or '').strip():
        out.append(fact('contact_phone', 'Contact phone', row.support_phone.strip()))
    if (row.primary_currency or '').strip():
        out.append(fact('currency', 'Prices in', row.primary_currency.strip().upper()))
    return out


def collect() -> list[dict]:
    """Every fact the store can state now, its own first, each key once."""
    from morpheus.core import MorpheusEvents, hook_registry

    try:
        facts = _own_facts()
    except Exception:  # noqa: BLE001 — no settings table during a deploy
        facts = []
    try:
        facts = hook_registry.filter(MorpheusEvents.STORE_FACTS, facts)
    except Exception:  # noqa: BLE001 — a broken owner must not take the list down
        logger.warning('store facts: a subscriber failed', exc_info=True)
    out, seen = [], set()
    for item in facts or []:
        if not isinstance(item, dict):
            continue
        key, label, value = (str(item.get(k) or '').strip() for k in ('key', 'label', 'value'))
        if key and label and value and key not in seen:
            seen.add(key)
            out.append({'key': key, 'label': label, 'value': value})
    return out
