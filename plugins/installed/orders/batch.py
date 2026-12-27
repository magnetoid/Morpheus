"""Shipping several orders in one go: the Orders list's "Ship…" page and Linda's
``orders.ship_many`` (v0.247.0).

Each order leaves in one parcel holding every unit still to send, through
``fulfilment.create_fulfillment`` like any other parcel, so the customer's email, a held
card's charge and the stock follow as they always do. Only an order that waits to be
shipped (``todo.to_ship``, what the home page counts) is taken: an unpaid one, or one
that left meanwhile, is named with the reason and the rest go on.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

logger = logging.getLogger('morpheus.orders')

#: The most orders one go takes: a page of the list.
MAX_ORDERS = 100
#: Recording a parcel may charge a held card at the gateway, about a second each, and a
#: web request is cut off at a minute. What does not fit stays in the queue, named.
SECONDS = 40


@dataclass
class Shipped:
    """What one go did: the order numbers shipped, ``(number, why)`` for the ones left
    alone, and the numbers it had no time for (they still wait)."""

    shipped: list[str] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)
    left: list[str] = field(default_factory=list)


def _open(order) -> list[tuple]:
    """``fulfilment.open_lines`` from the lines already read with the order."""
    from plugins.installed.orders.services import line_ships  # noqa: PLC0415

    return [
        (item, item.quantity - item.fulfilled_quantity)
        for item in order.items.all()
        if item.quantity > item.fulfilled_quantity and line_ships(item)
    ]


def partly_refunded(pks) -> set:
    """The orders among ``pks`` with a refund that is not a return's, also one still to be
    paid back by hand. The refund names no line, so what of it is still to be sent is a
    person's call, on the order's own page: a batch would send goods already paid back."""
    from plugins.installed.orders.models import Refund  # noqa: PLC0415
    from plugins.installed.orders.todo import _NOT_A_RETURN  # noqa: PLC0415

    return set(
        Refund.objects.filter(_NOT_A_RETURN, order__in=pks).values_list('order_id', flat=True)
    )


def line_edits(order) -> int:
    """How often the order's lines were edited (``editing``), to notice one since."""
    return int((order.metadata or {}).get('line_edits') or 0)


def waiting(orders) -> list[dict]:
    """``[{order, lines, units, ready, refunded}]`` for the orders of a page or a selection:
    what each still has to send, whether it waits to be shipped, and whether money went
    back on it (``partly_refunded``: not for a batch). Four queries,
    however many orders there are."""
    from django.db.models import prefetch_related_objects  # noqa: PLC0415

    from plugins.installed.orders import todo  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    orders = list(orders)
    if not orders:
        return []
    prefetch_related_objects(orders, 'items__product', 'items__variant')
    ready = set(
        todo.to_ship(Order.objects.filter(pk__in=[o.pk for o in orders])).values_list(
            'pk', flat=True
        )
    )
    refunded = partly_refunded([o.pk for o in orders])
    out = []
    for order in orders:
        lines = _open(order)
        out.append(
            {
                'order': order,
                'lines': lines,
                'units': sum(n for _item, n in lines),
                'ready': order.pk in ready,
                'refunded': order.pk in refunded,
            }
        )
    return out


def why_not(order) -> str:
    """Why an order is not waiting to be shipped, for the merchant."""
    from plugins.installed.orders.fulfilment import open_lines  # noqa: PLC0415

    if order.status in ('cancelled', 'refunded'):
        return f'it is {order.get_status_display().lower()}'
    if order.status in ('fulfilled', 'shipped', 'delivered') or not open_lines(order):
        return 'nothing in it is left to ship'
    if order.payment_status in ('unpaid', 'released'):
        return 'it is not paid yet'
    if partly_refunded([order.pk]):
        return 'money was refunded on it, so open it and choose what still goes out'
    return 'nothing in it is left to ship'


def ship_orders(parcels, *, carrier: str = '', seconds: float = SECONDS) -> Shipped:
    """Ship each order of ``parcels`` whole. A parcel is a dict: ``order_number``, and
    optionally ``tracking_number``, ``tracking_url``, and ``units`` and ``edits``, the number
    of units and of line edits the person saw: an order that changed since is left alone."""
    from plugins.installed.orders import todo  # noqa: PLC0415
    from plugins.installed.orders.fulfilment import (  # noqa: PLC0415
        FulfilmentError,
        create_fulfillment,
        marks_shipped_default,
        open_lines,
    )
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    result = Shipped()
    mark_shipped = marks_shipped_default()
    stop = time.monotonic() + seconds
    seen: set[str] = set()
    for parcel in parcels:
        number = str(parcel.get('order_number') or '').strip().lstrip('#')
        if not number or number in seen:
            continue
        seen.add(number)
        if len(seen) > MAX_ORDERS or time.monotonic() > stop:
            result.left.append(number)
            continue
        order = Order.objects.filter(order_number=number).first()
        if order is None:
            result.refused.append((number, 'there is no such order'))
            continue
        try:
            waits = todo.to_ship(Order.objects.filter(pk=order.pk)).exists()
            if not waits or partly_refunded([order.pk]):
                result.refused.append((number, why_not(order)))
                continue
            units, edits = parcel.get('units'), parcel.get('edits')
            if (units is not None and units != sum(n for _item, n in open_lines(order))) or (
                edits is not None and edits != line_edits(order)
            ):
                result.refused.append((number, 'its items changed meanwhile, look at it again'))
                continue
            create_fulfillment(
                order,
                None,
                tracking_number=str(parcel.get('tracking_number') or ''),
                tracking_url=str(parcel.get('tracking_url') or ''),
                carrier=carrier,
                mark_shipped=mark_shipped,
            )
        except FulfilmentError as exc:
            result.refused.append((number, str(exc)))
        except Exception:  # noqa: BLE001 — one bad order must not stop the others
            logger.exception('ship_orders: order %s failed', number)
            result.refused.append((number, 'it could not be recorded, try it on its own page'))
        else:
            result.shipped.append(number)
    return result
