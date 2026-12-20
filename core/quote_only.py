"""Whether a product is sold by quote, asked in one place (v0.228.0).

A product sold by quote has no price anywhere: no price on a page or card, no cart button,
no offer in the structured data, no row in a shopping feed, and no cart or checkout takes it.
The app that decides (quote_requests) answers PRODUCT_SOLD_BY_QUOTE; the cart, the orders,
seo, the feeds, GraphQL and the themes ask this module and never that app. No answer means
sold as usual.
"""

from __future__ import annotations

import logging

from django.utils.translation import gettext

from core.hooks import MorpheusEvents, hook_registry

logger = logging.getLogger(__name__)


class SoldByQuote(ValueError):
    """A cart or order was asked to take a product sold by quote."""

    def __init__(self, product_name: str):
        self.product_name = product_name
        super().__init__(
            gettext('%(name)s is sold by quote. Ask for a quote on its page.')
            % {'name': product_name}
        )


def _pk(product) -> str:
    if product is None:
        return ''
    if isinstance(product, dict):
        return str(product.get('id') or product.get('_id') or '')
    return str(getattr(product, 'pk', product) or '')


def by_quote(product) -> bool:
    """True when the product (a model, a GraphQL dict or a pk) is sold by quote. Never
    raises; remembered for the rest of the request, since a listing asks once per card."""
    pk = _pk(product)
    if not pk:
        return False
    from core.errors.context import current_request

    request = current_request.get(None)
    memo = getattr(request, '_morph_by_quote', None) if request is not None else None
    if memo is not None and pk in memo:
        return memo[pk]
    try:
        answer = bool(
            hook_registry.filter(MorpheusEvents.PRODUCT_SOLD_BY_QUOTE, False, product_id=pk)
        )
    except Exception:  # noqa: BLE001 — an answering app's failure sells as usual
        logger.exception('sold by quote: could not ask about %s', pk)
        answer = False
    if request is not None:
        if memo is None:
            memo = {}
            try:
                request._morph_by_quote = memo
            except AttributeError:
                return answer
        memo[pk] = answer
    return answer


def without_by_quote(queryset):
    """The products of ``queryset`` that are not sold by quote, for a feed or any list that
    states a price. Asks PRODUCTS_SOLD_BY_QUOTE once: {'all': bool, 'ids': [pk, ...]}."""
    try:
        answer = hook_registry.filter(MorpheusEvents.PRODUCTS_SOLD_BY_QUOTE, None) or {}
    except Exception:  # noqa: BLE001
        logger.exception('sold by quote: could not list the products')
        return queryset
    if answer.get('all'):
        return queryset.filter(product_type='service')
    ids = list(answer.get('ids') or [])
    return queryset.exclude(pk__in=ids) if ids else queryset


def refuse(product) -> None:
    """Raise SoldByQuote when the product is sold by quote."""
    if by_quote(product):
        raise SoldByQuote(str(getattr(product, 'name', '') or _pk(product)))
