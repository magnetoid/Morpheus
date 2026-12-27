"""Whether a product is sold by quote, asked in one place (v0.228.0).

A product sold by quote has no price anywhere: no price on a page or card, no cart button,
no offer in the structured data, no row in a shopping feed, and no cart or checkout takes it.
A store may show the price it keeps as a guide (``prices_shown``, v0.243.0): then pages, the API
and the files for AI tools name it, still with no offer, no feed row and no cart.
The app that decides (quote_requests) answers PRODUCT_SOLD_BY_QUOTE; the cart, the orders,
seo, the feeds, GraphQL and the themes ask this module and never that app. No answer means
sold as usual.
"""

from __future__ import annotations

import contextlib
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


def _type(product) -> str:
    if isinstance(product, dict):
        return str(product.get('productType') or product.get('product_type') or '')
    return str(getattr(product, 'product_type', '') or '')


def _all_answer(request) -> dict | None:
    """Every product sold by quote, asked once per request (a listing has many cards)."""
    memo = getattr(request, '_morph_quote_all', None) if request is not None else None
    if memo is not None:
        return memo
    try:
        answer = hook_registry.filter(MorpheusEvents.PRODUCTS_SOLD_BY_QUOTE, None)
    except Exception:  # noqa: BLE001 — an answering app's failure sells as usual
        logger.exception('sold by quote: could not list the products')
        answer = None
    memo = answer if isinstance(answer, dict) else {'all': False, 'ids': []}
    memo = {'all': bool(memo.get('all')), 'ids': {str(i) for i in memo.get('ids') or []}}
    if request is not None:
        with contextlib.suppress(AttributeError):
            request._morph_quote_all = memo
    return memo


def by_quote(product, kept: dict | None = None) -> bool:
    """True when the product (a model, a GraphQL dict or a pk) is sold by quote. Never
    raises. Inside a request the answer for every product is read once; a caller with many
    products and no request hands the same ``kept`` dict each time for the same."""
    pk = _pk(product)
    if not pk:
        return False
    from core.errors.context import current_request

    request = current_request.get(None)
    if request is not None or kept is not None:
        if request is not None:
            listed = _all_answer(request)
        else:
            listed = kept.get('quote_all') or kept.setdefault('quote_all', _all_answer(None))
        kind = _type(product)
        if not listed['all']:
            return pk in listed['ids']
        if kind:
            return kind != 'service'
    try:
        return bool(
            hook_registry.filter(MorpheusEvents.PRODUCT_SOLD_BY_QUOTE, False, product_id=pk)
        )
    except Exception:  # noqa: BLE001 — an answering app's failure sells as usual
        logger.exception('sold by quote: could not ask about %s', pk)
        return False


def prices_shown() -> bool:
    """True when the store shows a guide price on products sold by quote. Never raises:
    no answer, or a failing one, keeps the price off the page."""
    try:
        return bool(hook_registry.filter(MorpheusEvents.QUOTE_PRICES_SHOWN, False))
    except Exception:  # noqa: BLE001
        logger.exception('sold by quote: could not ask whether prices are shown')
        return False


def price_hidden(product, kept: dict | None = None) -> bool:
    """True when the product is sold by quote and its price is not for shoppers."""
    return by_quote(product, kept) and not prices_shown()


def in_use() -> bool:
    """True while the store sells anything by quote, so a theme knows whether to invite a
    shopper to ask for one. Asked once per request. Never raises."""
    from core.errors.context import current_request

    listed = _all_answer(current_request.get(None)) or {}
    return bool(listed.get('all') or listed.get('ids'))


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
