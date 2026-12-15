"""Which payment methods are paid later by design.

Cash on delivery and a bank transfer the merchant reconciles by hand. An app with such a
method of its own adds it through ``OFFLINE_GATEWAYS``, so it leaves with the app. Orders
placed with one are not abandoned checkouts: the unpaid-order sweep leaves them, and
their downloads are delivered when they are placed.
"""

from __future__ import annotations

#: The payments app's own.
_OWN = ('cod', 'manual')


def offline_gateways() -> tuple[str, ...]:
    from core.hooks import MorpheusEvents, hook_registry

    found = hook_registry.filter(MorpheusEvents.OFFLINE_GATEWAYS, list(_OWN))
    added = found if isinstance(found, list) else []
    return tuple(dict.fromkeys([*_OWN, *(str(slug) for slug in added if slug)]))


def is_offline(order) -> bool:
    return (getattr(order, 'payment_gateway', '') or '') in offline_gateways()
