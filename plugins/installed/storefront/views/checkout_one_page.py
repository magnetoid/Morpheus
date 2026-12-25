"""Single-page checkout — sprint priority #7.

Consolidates the 3-step flow (email/address → shipping → review) into
one scrollable page. The 3-step flow stays live at /checkout/ as a
fallback; the new flow lives at /checkout/quick/. Merchants can
A/B-test the two via the experiments plugin.

Why one-page wins for most shops:
  - Removes 2 navigation transitions; each one bleeds ~5% conversion.
  - All required info is visible up-front (no surprises late in the
    flow).
  - Mobile users can fill the entire form in a single thumb-scroll.

What we keep from the 3-step flow:
  - completeOrder GraphQL mutation — same backend.
  - Cart query, address fields, shipping-rate selection.
  - Stripe Payment Element on the redirect target (/checkout/payment/).

Guest-by-default: there is no "create account" gate before submission.
Authenticated users see a single "Save my info" checkbox at the
bottom of the form which links the order to their account.
"""

from __future__ import annotations

import logging

from django.db import transaction
from django.shortcuts import redirect, render

from api.client import internal_graphql
from core import checkout_fields
from core.security_headers import payment_page
from core.utils.countries import normalise_country
from plugins.installed.storefront.views._queries import CART_QUERY
from plugins.installed.storefront.views.checkout import (
    NO_DELIVERY_PRICE,
    _available_shipping_rates,
    _cart_has_digital,
    _cart_requires_shipping,
    _checkout_base_context,
    _nothing_to_pay,
    _withdrawal_waiver,
    guest_checkout_gate,
    rate_price,
    record_waiver,
    waiver_gate,
)

logger = logging.getLogger('morpheus.storefront.checkout_one_page')


def _fire_begin_checkout(request) -> None:
    """Fire BEGIN_CHECKOUT once per session (same flag as the legacy 3-step
    flow, so switching flows can't double-fire). This is the LIVE path —
    cart_abandonment + analytics were blind on it. Fail-soft: analytics must
    never break checkout."""
    try:
        if request.session.get('checkout_started'):
            return
        from morpheus.core import MorpheusEvents, hook_registry  # noqa: PLC0415
        from plugins.installed.orders.models import Cart  # noqa: PLC0415

        cart_obj = None
        if request.user.is_authenticated:
            cart_obj = Cart.objects.filter(customer=request.user).first()
        elif request.session.session_key:
            cart_obj = Cart.objects.filter(session_key=request.session.session_key).first()
        if cart_obj is not None:
            hook_registry.fire(
                MorpheusEvents.BEGIN_CHECKOUT,
                cart=cart_obj,
                customer=request.user if request.user.is_authenticated else None,
                request=request,
            )
            request.session['checkout_started'] = True
    except Exception:  # noqa: BLE001
        logger.warning('BEGIN_CHECKOUT hook failed', exc_info=True)


@payment_page
@guest_checkout_gate
def checkout_one_page(request):
    """Single-screen checkout — render or submit."""
    if request.method == 'GET':
        _fire_begin_checkout(request)
        return _render_form(request, addr=None, rate_id='', error='')

    addr = _collect_address(request)
    # Make GUEST carts reachable for abandonment recovery the moment an email
    # is typed — even if this submit later fails validation or payment.
    from .checkout import _stamp_checkout_email  # noqa: PLC0415

    _stamp_checkout_email(request, addr.get('email', ''))
    rate_id = (request.POST.get('shipping_rate_id') or '').strip()
    payment_method = (request.POST.get('payment_method') or '').strip()
    no_shipping = not _cart_requires_shipping(request)

    # EU digital-goods withdrawal waiver: a digital cart must carry the ticked
    # acknowledgement before we may supply the content ahead of the 14-day
    # window. Folded into the same error gate; recorded on the order below.
    missing = _missing_fields(addr, no_shipping=no_shipping)
    error = _validate(addr, no_shipping=no_shipping) or waiver_gate(request)
    # `quote` is the page's own script asking what this address costs: the same
    # page again with its delivery choices and totals, no complaint and no order.
    asking = bool(request.POST.get('quote'))
    if error or asking:
        return _render_form(
            request,
            addr=addr,
            rate_id=rate_id,
            error='' if asking else error,
            payment_method=payment_method,
            error_fields=[] if asking else missing,
        )

    cart_data = internal_graphql(CART_QUERY, request=request) or {}
    cart = cart_data.get('cart') or {}

    if no_shipping:
        rate_id = 'no-shipping'
    else:
        rate_id, error = _choose_rate(request, addr, rate_id, has_cart=bool(cart.get('id')))
    cart_id = (cart.get('id') or request.session.get('cart_id') or '').strip()
    if not cart_id:
        error = 'Your cart has expired — add items again to continue.'
    if error:
        return _render_form(
            request, addr=addr, rate_id=rate_id, error=error, payment_method=payment_method
        )

    payload = _submit_order(
        request=request,
        cart_id=cart_id,
        addr=addr,
        rate_id=rate_id,
        payment_method=payment_method,
    )
    errs = payload.get('errors') or []
    if errs:
        return _render_form(
            request,
            addr=addr,
            rate_id=rate_id,
            error='; '.join(e.get('message', 'Order failed.') for e in errs),
            payment_method=payment_method,
        )

    order_no = payload.get('orderNumber') or ''
    record_waiver(order_no)  # no-op when order_no is empty
    _remember_address(request, addr)
    client_secret = payload.get('paymentClientSecret') or ''
    redirect_url = payload.get('paymentRedirectUrl') or ''
    request.session['checkout_order_number'] = order_no
    request.session['checkout_client_secret'] = client_secret
    for k in (
        'checkout_address',
        'checkout_shipping_rate_id',
        'checkout_shipping_rate_label',
        'checkout_shown_rates',
    ):
        request.session.pop(k, None)

    if redirect_url:
        # Redirect-based gateway (PayPal): the shopper approves off-site;
        # the gateway's return view captures + lands on confirmation.
        target = redirect_url
    elif not client_secret:
        # No payment needed (free order / fully gift-carded). Send to
        # confirmation with public_token for guest access.
        return _redirect_to_confirmation(order_no)
    else:
        target = '/checkout/payment/'
    return redirect(target)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_ADDRESS_FIELDS = (
    'email',
    'first_name',
    'last_name',
    'address_line1',
    'address_line2',
    'city',
    'state',
    'postal_code',
    'country',
    'phone',
)


def _collect_address(request) -> dict[str, str]:
    return {f: (request.POST.get(f) or '').strip() for f in _ADDRESS_FIELDS}


def _choose_rate(request, addr: dict, rate_id: str, *, has_cart: bool) -> tuple[str, str]:
    """The delivery choice to order with, and why the order must wait ('' when it need not).

    The choices appear only once the address is known, so a price this page has not
    shown yet is shown first and never charged straight away."""
    rates = _available_shipping_rates(request, addr)
    if not rates:
        return '', NO_DELIVERY_PRICE if has_cart else ''
    # No choice, or one that is gone: the first on the list.
    chosen = next((r for r in rates if str(r['id']) == rate_id), rates[0])
    rate_id = str(chosen['id'])
    shown = request.session.get('checkout_shown_rates') or {}
    if shown.get(rate_id, '0') == rate_price(chosen):
        return rate_id, ''
    return rate_id, (
        f'Delivery to this address: {chosen["label"]}, {chosen["amount"]} '
        f'{chosen["currency"]}. Check it and place the order again.'
    )


_REQUIRED_TO_SHIP = (
    ('address_line1', 'street address'),
    ('city', 'city'),
    ('country', 'country'),
)


def _missing_fields(addr: dict, *, no_shipping: bool) -> list[str]:
    """The form's fields an order cannot go without, by name, for the page to mark."""
    missing = [] if addr.get('email') else ['email']
    if not no_shipping:
        missing += [field for field, _label in _REQUIRED_TO_SHIP if not addr.get(field)]
    return missing


def _validate(addr: dict, *, no_shipping: bool) -> str:
    if not addr.get('email'):
        return 'Please enter your email address.'
    if no_shipping:
        return ''
    missing = [label for field, label in _REQUIRED_TO_SHIP if not addr.get(field)]
    if missing:
        return f'Please fill in: {", ".join(missing)}.'
    return ''


def _shipping_input(addr: dict) -> dict:
    """Map the storefront address form to GraphQL ``AddressInput`` fields.

    NB: the input uses ``line1``/``line2`` (NOT ``addressLine1``/``2``) — see
    ``plugins/installed/orders/graphql/inputs.py``. Wrong names fail schema
    validation → 500 on checkout submit. Covered by a regression test.
    """
    return {
        'firstName': addr.get('first_name', ''),
        'lastName': addr.get('last_name', ''),
        'line1': addr.get('address_line1', ''),
        'line2': addr.get('address_line2', ''),
        'city': addr.get('city', ''),
        'state': addr.get('state', ''),
        'postalCode': addr.get('postal_code', ''),
        # 'uk' / 'United Kingdom' → 'GB'; zones and tax regions compare codes.
        'country': normalise_country(addr.get('country', '')),
        'phone': addr.get('phone', ''),
    }


def _submit_order(
    *, request, cart_id: str, addr: dict, rate_id: str, payment_method: str = ''
) -> dict:
    mutation = """
    mutation Complete($input: CompleteOrderInput!) {
      completeOrder(input: $input) {
        orderNumber
        paymentClientSecret
        paymentRedirectUrl
        errors { code message }
      }
    }
    """
    shipping_input = _shipping_input(addr)
    data = (
        internal_graphql(
            mutation,
            variables={
                'input': {
                    'cartId': cart_id,
                    'email': addr.get('email', ''),
                    'shippingAddress': shipping_input,
                    'shippingRateId': rate_id if rate_id != 'no-shipping' else None,
                    # Server validates against enabled_gateways(); empty /
                    # unknown / disabled → default (stripe).
                    'paymentGateway': payment_method or None,
                    # The extra fields' answers ({% checkout_fields %}).
                    'checkoutFields': checkout_fields.from_post(request.POST),
                },
            },
            request=request,
        )
        or {}
    )
    return data.get('completeOrder') or {}


def _remember_address(request, addr: dict) -> None:
    """ "Save this info for next time": a signed-in shopper's ticked box keeps the
    address they ordered to. Never costs the order."""
    user = getattr(request, 'user', None)
    if not (request.POST.get('save_info') and getattr(user, 'is_authenticated', False)):
        return
    try:
        from plugins.installed.customers import addresses  # noqa: PLC0415

        with transaction.atomic():
            addresses.remember(user, addr)
    except Exception:  # noqa: BLE001
        logger.warning('checkout: could not keep the address', exc_info=True)


def _redirect_to_confirmation(order_no: str):
    if not order_no:
        return redirect('/account/orders/')
    try:
        from plugins.installed.orders.models import Order  # noqa: PLC0415

        token = (
            Order.objects.filter(order_number=order_no)
            .values_list('public_token', flat=True)
            .first()
            or ''
        )
    except Exception:  # noqa: BLE001
        token = ''
    url = f'/order/confirmation/{order_no}/'
    if token:
        url = f'{url}?token={token}'
    return redirect(url)


def _render_form(
    request,
    *,
    addr: dict | None,
    rate_id: str,
    error: str,
    payment_method: str = '',
    error_fields: list[str] | None = None,
):
    ctx = _checkout_base_context(request)
    ctx['no_shipping_required'] = not _cart_requires_shipping(request)
    _waiver = _withdrawal_waiver()
    ctx['show_withdrawal_waiver'] = _waiver['enabled'] and _cart_has_digital(request)
    ctx['withdrawal_waiver_text'] = _waiver['text']
    # A first visit keeps the base context's prefill (a signed-in shopper's saved
    # address, else the store's country); a re-render shows what was typed.
    if addr is not None:
        ctx['form'] = addr
    ctx['error'] = error
    ctx['error_fields'] = ' '.join(error_fields or [])
    # Delivery is priced for the address the form shows, the first time too, so
    # its cost and the full total stand above the button before it is pressed.
    shown = ctx['form'] or {}
    ctx['rates'] = []
    if not ctx['no_shipping_required'] and shown.get('country'):
        try:
            ctx['rates'] = _available_shipping_rates(request, shown) or []
        except Exception:  # noqa: BLE001
            ctx['rates'] = []
    if ctx['rates'] and not any(str(r['id']) == rate_id for r in ctx['rates']):
        rate_id = str(ctx['rates'][0]['id'])  # no choice, or one that is gone
    ctx['selected_rate_id'] = rate_id
    if ctx['rates']:
        ctx['totals'] = _totals_for(request, ctx['cart'], shown, rate_id) or ctx['totals']
    request.session['checkout_shown_rates'] = {str(r['id']): rate_price(r) for r in ctx['rates']}
    ctx['nothing_to_pay'] = _nothing_to_pay(request, ctx.get('totals'))
    ctx['payment_methods'] = [] if ctx['nothing_to_pay'] else _payment_methods(request)
    # Keep the shopper's pick across re-renders; default to the gateway the
    # picker flags as default (Stripe when it is set up, else the first method
    # that can take payment) so a working method is pre-selected.
    if not payment_method:
        payment_method = next(
            (m['slug'] for m in ctx['payment_methods'] if m.get('is_default')), ''
        )
    ctx['selected_payment_method'] = payment_method
    return render(request, 'storefront/checkout_one_page.html', ctx)


_TOTALS_FOR_ADDRESS = """
query Totals($cartId: ID!, $address: AddressInput, $rate: String) {
  cartTotals(cartId: $cartId, address: $address, shippingRateId: $rate) {
    subtotal { amount currency }
    discount { amount currency }
    shipping { amount currency }
    tax { amount currency }
    total { amount currency }
  }
}
"""


def _totals_for(request, cart: dict, addr: dict, rate_id: str) -> dict:
    """The summary's rows for this address and delivery choice; {} when they
    cannot be worked out (the page then keeps the cart's own)."""
    cart_id = (cart.get('id') or request.session.get('cart_id') or '').strip()
    if not cart_id:
        return {}
    try:
        data = internal_graphql(
            _TOTALS_FOR_ADDRESS,
            variables={'cartId': cart_id, 'address': _shipping_input(addr), 'rate': rate_id},
            request=request,
        )
        totals = dict((data or {}).get('cartTotals') or {})
    except Exception:  # noqa: BLE001 — the summary must never cost the checkout
        return {}
    for key in ('discount', 'shipping', 'tax'):
        try:
            if float((totals.get(key) or {}).get('amount') or 0) == 0:
                totals.pop(key, None)
        except (TypeError, ValueError):
            totals.pop(key, None)
    return totals


def _payment_methods(request=None) -> list[dict]:
    """Enabled gateways for the checkout picker via CHECKOUT_GATEWAYS.

    The payments plugin subscribes with its enabled-gateway dicts; the bus
    isolates a broken handler and a disabled plugin simply never answers —
    either way the picker degrades to [] instead of breaking checkout.
    """
    from morpheus.core import MorpheusEvents, hook_registry  # noqa: PLC0415

    user = getattr(request, 'user', None)
    # A download can't be paid in cash on delivery: say whether every line ships.
    ships = not _cart_has_digital(request) if request is not None else True
    return hook_registry.filter(MorpheusEvents.CHECKOUT_GATEWAYS, [], user=user, ships=ships) or []
