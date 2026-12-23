"""Cart tokens: a headless shop keeps its anonymous cart without the store's cookie (R12).

``issue(cart)`` signs the cart's id (its own salt, 30 days); sent back as
``X-Cart-Token`` it opens that cart, and only while the cart has no customer: once a
shopper signs in with it, the cart is theirs and the customer token reaches it.
"""

from __future__ import annotations

from datetime import timedelta

from django.core import signing

SALT = 'morpheus.cart-token'
MAX_AGE = timedelta(days=30)
HEADER = 'HTTP_X_CART_TOKEN'


def issue(cart) -> str:
    return signing.TimestampSigner(salt=SALT).sign(str(cart.pk))


def cart_id_for(token) -> str | None:
    if not token or not isinstance(token, str) or len(token) > 200:
        return None
    try:
        return signing.TimestampSigner(salt=SALT).unsign(token, max_age=MAX_AGE)
    except signing.BadSignature:
        return None


def header_cart_id(request) -> str | None:
    """The cart the request's ``X-Cart-Token`` names, or None."""
    meta = getattr(request, 'META', None) or {}
    return cart_id_for(meta.get(HEADER))


def opens(request, cart) -> bool:
    """True when the request's cart token names this anonymous cart."""
    return cart.customer_id is None and header_cart_id(request) == str(cart.pk)
