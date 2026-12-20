"""The price a shopper is shown for a product, which is the price they are charged.

Product pages, cards, quick search and GraphQL all ask here. The cart asks
``orders.services._resolve_unit_price``, which hands the same edition and the same
customer to the same filter (``core.pricing.apply_price_filter``).

Feeds, sitemaps and exports pass no customer: they publish the public price.
"""

from __future__ import annotations

from djmoney.money import Money

from core.pricing import apply_price_filter


def signed_in(request):
    """The customer a request belongs to, or None for a guest."""
    user = getattr(request, 'user', None) if request is not None else None
    return user if getattr(user, 'is_authenticated', False) else None


def shopper_price(product, *, variant=None, customer=None) -> Money | None:
    """What ``customer`` (None: anyone) pays for ``product``, or for one ``variant``.

    A variable product answers its cheapest edition *after* the rules: a price
    agreed for one edition can make it the cheapest. A free download counts only
    while every edition is free, as in ``cheapest_variant_price``.
    """
    if variant is not None:
        price = variant.effective_price
        if price is None:
            return None
        return apply_price_filter(price, product=product, customer=customer, variant=variant)
    if product.product_type == 'variable':
        paid, free = None, None
        for edition in product.variants.all():
            if not edition.is_active:
                continue
            price = shopper_price(product, variant=edition, customer=customer)
            if price is None:
                continue
            if edition.is_free:
                free = free or price
            elif paid is None or price.amount < paid.amount:
                paid = price
        # `free` is Money(0), which is falsy: compare with None.
        if paid is not None or free is not None:
            return paid if paid is not None else free
    if product.price is None:
        return None
    return apply_price_filter(product.price, product=product, customer=customer)


def shown_price(product, *, variant=None, customer=None) -> Money | None:
    """The price a shopper may be shown: ``shopper_price``, or None for a product sold by
    quote (core/quote_only.py), which has no price on any page, card, suggestion or feed.
    Pricing a quote or an order keeps calling ``shopper_price``."""
    from core.quote_only import by_quote

    if by_quote(product):
        return None
    return shopper_price(product, variant=variant, customer=customer)
