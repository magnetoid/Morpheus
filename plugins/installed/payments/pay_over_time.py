"""Pay in installments, said beside a price: Stripe's Payment Method Messaging Element.

Stripe writes the message ("4 payments of ...", "from ... a month"), the terms link and
the rule for who may see it, names the lenders switched on in the merchant's Stripe
account, and shows nothing for an amount or a country none of them serves. The shop only hands over an amount, so it never states a rate or a monthly
figure of its own. The shopper chooses the method on the payment step, where Stripe's
Payment Element lists whatever the merchant switched on in Stripe.
"""

from __future__ import annotations

import logging

from core.utils.countries import store_country
from plugins.installed.payments.services.money import amount_to_minor

logger = logging.getLogger('morpheus.payments.pay_over_time')


def _offered(user) -> bool:
    """The merchant shows it and Stripe can take the payment; asked before any pricing."""
    from plugins.installed.payments.express import _setting, stripe_ready  # noqa: PLC0415

    return bool(_setting('pay_over_time', False)) and stripe_ready(user=user)


def _config(amount: int, currency: str, variants: dict | None = None) -> dict:
    """What the element is handed. No list of lenders: Stripe names the ones switched on
    in the merchant's account, which are the ones the payment step offers."""
    from plugins.installed.payments.services.stripe import PaymentService  # noqa: PLC0415

    return {
        'key': PaymentService.get_stripe_public_key(),
        'currency': currency.upper(),
        'amount': amount,
        'variants': variants or {},
    }


def _minor(price) -> int:
    if not isinstance(price, dict) or not price.get('currency'):
        return 0
    try:
        return amount_to_minor(price.get('amount') or 0, price['currency'])
    except (ArithmeticError, TypeError, ValueError):
        return 0


def product_offer(product, request) -> dict:
    """For the product page's own dict, whose prices are already this shopper's.

    A product sold by quote has no price in it, so it gets no message.
    """
    if not isinstance(product, dict):
        return {}
    price = product.get('price')
    amount = _minor(price)
    if amount <= 0 or not _offered(getattr(request, 'user', None)):
        return {}
    # A free edition stays in, at 0: the message goes while the shopper has it chosen.
    variants = {
        str(v['id']): _minor(v['price'])
        for v in product.get('variants') or []
        if v.get('id') and isinstance(v.get('price'), dict)
    }
    return _config(amount, price['currency'], variants)


def cart_offer(request) -> dict:
    """For the cart page, on the total the wallet buttons use."""
    from plugins.installed.payments.express import quote, session_cart  # noqa: PLC0415

    if request is None or not _offered(getattr(request, 'user', None)):
        return {}
    cart = session_cart(request)
    if cart is None:
        return {}
    try:
        total = quote(cart, {'country': store_country()})
    except Exception:  # noqa: BLE001 — a message never takes the cart page down
        logger.warning('pay over time: could not price the cart', exc_info=True)
        return {}
    return _config(total['amount'], total['currency']) if total['amount'] > 0 else {}
