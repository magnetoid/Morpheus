"""Storefront price rendering — the shelf must agree with the PDP.

``PRODUCT_CALCULATE_PRICE`` (v0.38) is applied on the PDP's GraphQL resolver and
on the charge path in ``CartService.add_item``. The listing surfaces were missed: ``_product_card.html`` renders
``Product.display_price`` straight off the ORM row, which never runs the filter.
The moment a merchant writes a Functions pricing rule or turns on AI dynamic
pricing, the shelf showed one price while the PDP and cart showed another —
exactly the divergence the seam exists to prevent.

Applied HERE rather than inside ``Product.display_price`` deliberately: that
property is also read by product feeds, exports and the dashboard, and a
shopper-specific dynamic price has no business in a Google feed or an admin
list. This filter is the storefront read layer only.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def storefront_price(context, product):
    """Return the shopper-facing price for ``product`` (``None`` if it has none).

    Accepts either an ORM ``Product`` (listing surfaces) or the GraphQL dict the
    PDP/home pass around — the dict path is already filtered upstream, so it is
    returned untouched rather than double-filtered.
    """
    if product is None:
        return None
    from core.quote_only import by_quote

    if by_quote(product):  # sold by quote: no price anywhere (v0.228.0)
        return None

    # GraphQL/serialised shape: already filtered at its own read layer.
    if isinstance(product, dict):
        return product.get('display_price') or product.get('price')

    from plugins.installed.catalog.shopper_price import shown_price, signed_in

    return shown_price(product, customer=signed_in(context.get('request')))


@register.simple_tag(takes_context=True)
def price_on_request(context, product) -> str:
    """What stands in the price's place on a product sold by quote: "Price on request", or
    the price the store keeps on it as a guide, when it shows those (core/quote_only.py)."""
    from django.utils.translation import gettext

    from core.quote_only import prices_shown

    price = _guide_price(context, product) if prices_shown() else None
    if not priced(price):
        return gettext('Price on request')
    from core.templatetags.morph import money_filter

    return gettext('Guide price %(price)s') % {'price': money_filter(price)}


def _guide_price(context, product):
    from plugins.installed.catalog.models import Product
    from plugins.installed.catalog.shopper_price import shopper_price, signed_in

    if isinstance(product, dict):
        if priced(product.get('price')):
            return product['price']
        # The product page's dict has had its prices taken out.
        pk = product.get('id') or product.get('_id')
        product = Product.objects.filter(pk=pk).first() if pk else None
    if product is None:
        return None
    return shopper_price(product, customer=signed_in(context.get('request')))


@register.filter
def priced(price) -> bool:
    """True for a price above 0, given as ``Money`` or the GraphQL dict
    (``{amount, currency}``). A price of 0 on a product that is not free means
    nothing prices it yet: a card shows no price. A GraphQL dict is truthy
    whatever its amount, so ``{% if card_price %}`` printed $0.00."""
    amount = price.get('amount') if isinstance(price, dict) else getattr(price, 'amount', None)
    if amount is None:
        return False
    try:
        return Decimal(str(amount)) > 0
    except (InvalidOperation, ValueError):
        return False
