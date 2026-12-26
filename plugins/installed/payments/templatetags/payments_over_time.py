"""`{% load payments_over_time %}`: the installments message beside a price."""

from __future__ import annotations

from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def pay_over_time(context, where: str) -> dict:
    """The element's settings for the ``product`` or the ``cart`` page, {} for no message."""
    from plugins.installed.payments.pay_over_time import cart_offer, product_offer

    request = context.get('request')
    if where == 'cart':
        return cart_offer(request)
    return product_offer(context.get('product'), request)
