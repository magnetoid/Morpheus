"""When checkout must ask where a download buyer lives (v0.205.0).

A book may be sold only in some countries (core/sale_countries.py). A line that ships
is judged by its shipping address; a cart of downloads has no address, so checkout
asks for the buyer's country (``buyer_country``, a CHECKOUT_FIELDS answer), checked
together with the country of their connection when the order is placed.
"""

from __future__ import annotations

from core.sale_countries import rule_for


def needs_stated_country(cart) -> bool:
    """No line ships, and some line's product is sold in some countries only."""
    from plugins.installed.orders.services import line_ships  # noqa: PLC0415

    if cart is None:
        return False
    items = list(cart.items.select_related('product', 'variant'))
    if not items or any(line_ships(item) for item in items):
        return False
    for product_id in {item.product_id for item in items if item.product_id}:
        rule = rule_for(product_id)
        if rule is not None and rule.rule != 'everywhere':
            return True
    return False


def cart_of(request):
    """The cart a checkout request works on: the session's ``cart_id``, or None."""
    from plugins.installed.orders.models import Cart  # noqa: PLC0415

    session = getattr(request, 'session', None)
    cart_id = session.get('cart_id') if session is not None else None
    if not cart_id:
        return None
    try:
        return Cart.objects.filter(pk=cart_id).first()
    except (ValueError, TypeError):
        return None
