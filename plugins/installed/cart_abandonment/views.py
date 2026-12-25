"""Public cart-recovery routes — the one-click unsubscribe endpoint."""

from __future__ import annotations

from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods


@csrf_exempt
@require_http_methods(['GET', 'POST'])
def unsubscribe_view(request, token: str):
    """One-click cart-recovery unsubscribe.

    GET is the human clicking the email-footer link; POST is the RFC 8058
    ``List-Unsubscribe-Post`` flow (Gmail/Yahoo hit the URL with a bare POST,
    no CSRF token — the unguessable token IS the auth, and the action only ever
    *adds* a suppression, so it's idempotent and safe)."""
    from plugins.installed.cart_abandonment.services import suppress_from_token

    email = suppress_from_token(token)
    return render(
        request,
        'cart_abandonment/unsubscribed.html',
        {'ok': email is not None, 'email': email or ''},
        status=200 if email is not None else 404,
    )


def open_cart(request, token: str):
    """The reminder email's link: show the shopper their cart.

    A guest's cart is moved to this browser, so the link works on another
    device; a GET may do that because it only ever shows the link's own cart to
    whoever holds the link. A customer's cart is never handed over: they see it
    once signed in. A visitor who already has things in their cart keeps it.
    """
    from django.db import transaction
    from django.db.models import Q
    from django.shortcuts import redirect

    from plugins.installed.cart_abandonment.services import cart_id_from_token
    from plugins.installed.orders.models import Cart

    to_cart = redirect('/cart/')
    cart_id = cart_id_from_token(token)
    if not cart_id or request.user.is_authenticated:
        return to_cart
    if not request.session.session_key:
        request.session.save()
    with transaction.atomic():
        cart = (
            Cart.objects.select_for_update()
            .filter(id=cart_id, customer=None, items__isnull=False)
            .first()
        )
        if cart is None:
            return to_cart
        # This browser's own carts: the one its session names, and any filed under
        # its session key. A filled one is kept; an empty one makes way, because two
        # guest carts under one key break the next add to cart.
        key = request.session.session_key
        mine = Cart.objects.filter(customer=None).exclude(pk=cart.pk)
        mine = mine.filter(Q(id=request.session.get('cart_id') or None) | Q(session_key=key))
        if mine.filter(items__isnull=False).exists():
            return to_cart
        mine.delete()
        cart.session_key = key
        cart.save(update_fields=['session_key'])
    # The cart page and checkout find a browser's cart by this key.
    request.session['cart_id'] = str(cart.pk)
    return to_cart
