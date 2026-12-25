"""Telling the store an order has arrived (v0.238.5).

``announce(order)`` fires ``ORDER_RECEIVED`` once per order, at the moment the
store should act on it: when it is paid, when its card is held (payments calls
this), or when it is placed with a method paid later (cash on delivery, bank
transfer, on account). A card order still waiting for its payment is not
announced: most of those are abandoned at the payment step.

Who hears it is each subscriber's business: notifications_center shows it in
the staff bell (each person can mute it there), and this module emails the
address in orders' ``new_order_email`` when the store names one.
"""

from __future__ import annotations

import logging

from django.db import transaction

from morpheus.core import MorpheusEvents, hook_registry

logger = logging.getLogger('morpheus.orders')

_MARK = 'announced'


def announce(order) -> bool:
    """Fire ORDER_RECEIVED for ``order`` unless it already was. True when fired."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    with transaction.atomic():
        stored = Order.objects.select_for_update().filter(pk=order.pk).first()
        if stored is None or (stored.metadata or {}).get(_MARK):
            return False
        stored.metadata = {**(stored.metadata or {}), _MARK: True}
        stored.save(update_fields=['metadata'])
    if isinstance(getattr(order, 'metadata', None), dict):
        order.metadata[_MARK] = True
    hook_registry.fire(MorpheusEvents.ORDER_RECEIVED, order=order)
    return True


def email_address() -> str:
    from plugins.registry import app_registry  # noqa: PLC0415

    plugin = app_registry.get('orders')
    try:
        return str(plugin.get_config_value('new_order_email', '') or '').strip() if plugin else ''
    except Exception:  # noqa: BLE001 — a config problem sends nothing
        return ''


def send_email(order) -> None:
    """The store's own new-order email, to ``new_order_email`` when set."""
    to = email_address()
    if not to:
        return
    from core.emails import send_templated_email  # noqa: PLC0415
    from core.utils.site import site_base_url  # noqa: PLC0415

    send_templated_email(
        'order_received_staff',
        to=to,
        subject=f'New order #{order.order_number}',
        ctx={
            'order': order,
            'items': list(order.items.all()),
            'order_url': f'{site_base_url().rstrip("/")}/dashboard/orders/{order.order_number}/',
        },
    )
