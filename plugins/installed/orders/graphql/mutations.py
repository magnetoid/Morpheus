"""Cart + checkout mutations exposed by the orders plugin."""

from __future__ import annotations

import strawberry

from api.graphql_permissions import mutation_scope_error as _check_scope
from core.graphql.types import ErrorType
from core.quote_only import SoldByQuote
from core.sale_countries import CountryNeeded, NotSoldInCountry, connection_country
from plugins.installed.orders.graphql._ownership import load_owned_cart, load_owned_item
from plugins.installed.orders.graphql.inputs import AddressInput
from plugins.installed.orders.graphql.types import CartType
from plugins.installed.orders.services import CartService, DeliveryChoiceNeeded

# ── Inputs ─────────────────────────────────────────────────────────────────────


@strawberry.input
class AddToCartInput:
    product_id: str = strawberry.field(description='UUID of the product')
    quantity: int = strawberry.field(description='Quantity to add')
    variant_id: str | None = strawberry.field(
        default=None, description='UUID of variant (optional)'
    )
    session_key: str = strawberry.field(
        default='',
        description='Deprecated + ignored: the cart is bound to your own session cookie. '
        'Kept for backward compatibility; supplying it has no effect.',
    )


@strawberry.input
class UpdateCartItemInput:
    item_id: str
    quantity: int


@strawberry.input
class RemoveCartItemInput:
    item_id: str


@strawberry.input
class ApplyCouponInput:
    cart_id: str
    code: str


@strawberry.input
class ApplyGiftCardInput:
    cart_id: str
    code: str


@strawberry.input
class CompleteOrderInput:
    cart_id: str
    email: str
    shipping_address: AddressInput
    billing_address: AddressInput | None = None
    shipping_rate_id: str | None = None
    # Registry slug of the chosen payment gateway (stripe / manual / cod /
    # test). Optional + validated server-side: empty/unknown/disabled →
    # the default gateway (stripe). The client never picks a disabled one.
    payment_gateway: str | None = None
    # Answers to the checkout's extra fields, by key (core/checkout_fields.py): a
    # note, a gift message, the terms tick. Keys no app declared are dropped, and a
    # missing required answer refuses the order with CHECKOUT_FIELDS.
    checkout_fields: strawberry.scalars.JSON | None = None


@strawberry.input
class SetShippingRateInput:
    cart_id: str
    shipping_rate_id: str


# ── Payloads ───────────────────────────────────────────────────────────────────


@strawberry.type
class CartPayload:
    cart: CartType | None
    errors: list[ErrorType]


@strawberry.type
class OrderPayload:
    order_number: str = ''
    payment_client_secret: str = ''
    # Redirect-based gateways (PayPal): send the shopper here to approve.
    payment_redirect_url: str = ''
    errors: list[ErrorType] = strawberry.field(default_factory=list)


# ── Mutations ──────────────────────────────────────────────────────────────────


@strawberry.type
class OrdersMutationExtension:
    @strawberry.mutation(description='Select a shipping rate for a cart (stores it on the cart).')
    def set_shipping_rate(self, info: strawberry.Info, input: SetShippingRateInput) -> CartPayload:
        cart, err = load_owned_cart(info, input.cart_id)
        if err:
            return CartPayload(cart=None, errors=[err])

        cart.metadata = dict(cart.metadata or {})
        cart.metadata['shipping_rate_id'] = (input.shipping_rate_id or '').strip()
        cart.save(update_fields=['metadata', 'updated_at'])
        return CartPayload(cart=cart, errors=[])

    @strawberry.mutation(description='Add an item to a cart (creates the cart if needed).')
    def add_to_cart(self, info: strawberry.Info, input: AddToCartInput) -> CartPayload:
        try:
            request = (
                info.context.get('request')
                if isinstance(info.context, dict)
                else getattr(info.context, 'request', None)
            )
            customer = getattr(request, 'user', None) if request else None
            customer = customer if (customer and customer.is_authenticated) else None
            # `input.session_key` is IGNORED (a caller-supplied key let anyone
            # add to — and read back — another visitor's cart). The session is
            # derived from the request cookie; mint one when absent so the
            # anonymous cart gets a real owner instead of the shared ''-key cart.
            from plugins.installed.orders import cart_tokens
            from plugins.installed.orders.models import Cart

            # A headless shop's X-Cart-Token names its anonymous cart (R12); no session
            # is minted for it.
            cart = None
            token_cart_id = cart_tokens.header_cart_id(request)
            if token_cart_id and customer is None:
                cart = Cart.objects.filter(id=token_cart_id, customer__isnull=True).first()
            # A cookieless shop (either token) keeps no session; a browser does.
            keeps_session = (
                cart is None
                and request is not None
                and hasattr(request, 'session')
                and not getattr(request, '_morpheus_customer_token', False)
            )
            if cart is None:
                session_key = ''
                if keeps_session:
                    if not request.session.session_key:
                        request.session.create()
                    session_key = request.session.session_key or ''
                cart = CartService.get_or_create_cart(session_key=session_key, customer=customer)
            currency = ''
            if request is not None and hasattr(request, 'session'):
                currency = (request.session.get('display_currency') or '').strip().upper()
            CartService.add_item(
                cart=cart,
                product_id=input.product_id,
                quantity=max(1, input.quantity),
                variant_id=input.variant_id,
                currency=currency or None,
                connection_country=connection_country(request),
            )
            if keeps_session and not request.session.get('cart_id'):
                request.session['cart_id'] = str(cart.id)
            return CartPayload(cart=cart, errors=[])
        except SoldByQuote as e:
            return CartPayload(cart=None, errors=[ErrorType(code='SOLD_BY_QUOTE', message=str(e))])
        except (NotSoldInCountry, CountryNeeded) as e:
            return CartPayload(
                cart=None, errors=[ErrorType(code='NOT_SOLD_IN_COUNTRY', message=str(e))]
            )
        except Exception as e:  # noqa: BLE001 — surface domain failure as ErrorType
            return CartPayload(
                cart=None, errors=[ErrorType(code='ADD_TO_CART_ERROR', message=str(e))]
            )

    @strawberry.mutation(description='Update the quantity of a single line item.')
    def update_cart_item(self, info: strawberry.Info, input: UpdateCartItemInput) -> CartPayload:
        item, err = load_owned_item(info, input.item_id)
        if err:
            return CartPayload(cart=None, errors=[err])
        try:
            qty = max(0, int(input.quantity))
            cart = item.cart
            if qty == 0:
                item.delete()
            else:
                item.quantity = qty
                item.save(update_fields=['quantity'])
            return CartPayload(cart=cart, errors=[])
        except Exception as e:  # noqa: BLE001
            return CartPayload(cart=None, errors=[ErrorType(code='UPDATE_ERROR', message=str(e))])

    @strawberry.mutation(description='Remove a single line item from a cart.')
    def remove_cart_item(self, info: strawberry.Info, input: RemoveCartItemInput) -> CartPayload:
        item, err = load_owned_item(info, input.item_id)
        if err:
            return CartPayload(cart=None, errors=[err])
        cart = item.cart
        item.delete()
        return CartPayload(cart=cart, errors=[])

    @strawberry.mutation(description='Apply a coupon code to a cart.')
    def apply_coupon(self, info: strawberry.Info, input: ApplyCouponInput) -> CartPayload:
        cart, err = load_owned_cart(info, input.cart_id)
        if err:
            return CartPayload(cart=None, errors=[err])

        try:
            from plugins.installed.marketing.models import Coupon
            from plugins.installed.marketing.scope import refusal

            coupon = Coupon.objects.filter(code__iexact=input.code, is_active=True).first()
            if coupon is None:
                return CartPayload(
                    cart=cart,
                    errors=[
                        ErrorType(code='INVALID_COUPON', message='Coupon not found or expired.')
                    ],
                )
            reason = refusal(coupon, cart.items.select_related('product', 'variant').all())
            if reason:
                return CartPayload(
                    cart=cart, errors=[ErrorType(code='INVALID_COUPON', message=reason)]
                )
            cart.coupon = coupon
            cart.save(update_fields=['coupon', 'updated_at'])
        except ImportError:
            pass  # marketing optional
        except Exception:  # noqa: BLE001 — coupon model not yet migrated
            import logging

            logging.getLogger('morpheus.orders').warning('Suppressed exception', exc_info=True)
        return CartPayload(cart=cart, errors=[])

    @strawberry.mutation(description='Remove the applied coupon from a cart.')
    def remove_coupon(self, info: strawberry.Info, input: ApplyCouponInput) -> CartPayload:
        cart, err = load_owned_cart(info, input.cart_id)
        if err:
            return CartPayload(cart=None, errors=[err])
        if cart.coupon_id is not None:
            cart.coupon = None
            cart.save(update_fields=['coupon', 'updated_at'])
        return CartPayload(cart=cart, errors=[])

    @strawberry.mutation(
        description='Apply a gift card to a cart. Discount is applied at order time.'
    )
    def apply_gift_card(self, info: strawberry.Info, input: ApplyGiftCardInput) -> CartPayload:  # noqa: PLR0911
        cart, err = load_owned_cart(info, input.cart_id)
        if err:
            return CartPayload(cart=None, errors=[err])

        code = (input.code or '').strip().upper()
        if not code:
            return CartPayload(
                cart=cart,
                errors=[ErrorType(code='INVALID_GIFT_CARD', message='Enter a gift card code.')],
            )

        try:
            from django.utils import timezone

            from plugins.installed.gift_cards.services import lookup

            card = lookup(code)
            if card is None:
                return CartPayload(
                    cart=cart,
                    errors=[ErrorType(code='INVALID_GIFT_CARD', message='Gift card not found.')],
                )
            if card.state != 'active':
                return CartPayload(
                    cart=cart,
                    errors=[
                        ErrorType(code='INVALID_GIFT_CARD', message='Gift card is not active.')
                    ],
                )
            if card.expires_at and card.expires_at < timezone.now():
                return CartPayload(
                    cart=cart,
                    errors=[ErrorType(code='INVALID_GIFT_CARD', message='Gift card has expired.')],
                )
            if card.balance.amount <= 0:
                return CartPayload(
                    cart=cart,
                    errors=[
                        ErrorType(
                            code='INVALID_GIFT_CARD', message='Gift card has no balance left.'
                        )
                    ],
                )
            cart.gift_card = card
            cart.save(update_fields=['gift_card', 'updated_at'])
        except ImportError:
            return CartPayload(
                cart=cart,
                errors=[
                    ErrorType(code='UNAVAILABLE', message='Gift cards plugin is not installed.')
                ],
            )
        except Exception as e:  # noqa: BLE001
            return CartPayload(cart=cart, errors=[ErrorType(code='APPLY_FAILED', message=str(e))])
        return CartPayload(cart=cart, errors=[])

    @strawberry.mutation(description='Remove the applied gift card from a cart.')
    def remove_gift_card(self, info: strawberry.Info, input: ApplyGiftCardInput) -> CartPayload:
        # `input.code` is ignored; we just need the cart_id.
        cart, err = load_owned_cart(info, input.cart_id)
        if err:
            return CartPayload(cart=None, errors=[err])
        cart.gift_card = None
        cart.save(update_fields=['gift_card', 'updated_at'])
        return CartPayload(cart=cart, errors=[])

    @strawberry.mutation(
        description='Complete checkout: create the order, fire order.placed, return the Stripe client_secret.'
    )
    def complete_order(self, info: strawberry.Info, input: CompleteOrderInput) -> OrderPayload:  # noqa: PLR0911
        from django.db import transaction

        from plugins.installed.orders.services import OrderService

        # Ownership FIRST: completing someone else's cart would mint an order
        # against their reserved stock with the attacker's address/email.
        cart, err = load_owned_cart(info, input.cart_id)
        if err:
            return OrderPayload(errors=[err])
        cart = (
            type(cart)
            .objects.prefetch_related('items', 'items__product', 'items__variant')
            .get(pk=cart.pk)
        )

        if not cart.items.exists():
            return OrderPayload(errors=[ErrorType(code='EMPTY_CART', message='Cart is empty.')])

        request = (
            info.context.get('request')
            if isinstance(info.context, dict)
            else getattr(info.context, 'request', None)
        )
        answers, refusal = _shopper_answers(request, input, cart)
        if refusal is not None:
            return OrderPayload(errors=[refusal])

        ship = _address_dict(input.shipping_address)
        bill = _address_dict(input.billing_address) if input.billing_address else ship

        try:
            affiliate_code = ''
            if request is not None:
                affiliate_code = (request.COOKIES.get('morph_aff') or '').strip()
            if affiliate_code:
                ship['affiliate_code'] = affiliate_code
        except Exception:
            import logging

            logging.getLogger('morpheus.orders').warning('Suppressed exception', exc_info=True)

        if input.shipping_rate_id:
            cart.metadata = dict(cart.metadata or {})
            cart.metadata['shipping_rate_id'] = (input.shipping_rate_id or '').strip()
            cart.save(update_fields=['metadata', 'updated_at'])

        # Atomicity contract: order creation AND payment-intent creation
        # succeed together or roll back together. The previous code
        # created the order, then created the intent outside the atomic
        # block, then swallowed any Stripe error — leaving a "real"
        # order in the database with no payment intent, no client_secret
        # the customer could confirm against. Merchants then fulfilled
        # unpaid orders (direct revenue loss) and customers saw a
        # blank checkout. Now: if Stripe can't issue an intent, the
        # order is rolled back and the customer gets a retryable error.
        try:
            from plugins.installed.payments.services.routing import (
                create_payment_intent_for,
            )

            # Anonymous experiment/recommendation attribution — same literal-
            # cookie pattern as morph_aff above (experiments.services.VISITOR_COOKIE;
            # frozen by experiments' test_visitor_cookie_contract).
            visitor_id = ''
            if request is not None:
                visitor_id = (request.COOKIES.get('morph_visitor') or '').strip()

            from core.consent import stamp as consent_stamp

            with transaction.atomic():
                order = OrderService.create_from_cart(
                    cart=cart,
                    email=input.email,
                    shipping_address=ship,
                    billing_address=bill,
                    visitor_id=visitor_id,
                    consent=consent_stamp(request),
                    checkout_fields=answers,
                    connection_country=connection_country(request),
                )
                # (create_from_cart raises GiftCardRedeemFailed / CouponNoLongerValid
                # / InsufficientStockError directly on a bad checkout, rolling this
                # block back — the caller-level except turns it into CHECKOUT_FAILED.)
                if order.total.amount <= 0:
                    # Nothing to pay (a free download, a cart a gift card covers):
                    # no gateway takes 0, so the order is paid here and the
                    # shopper goes straight to the confirmation page.
                    from plugins.installed.orders.services import settle_free_order

                    settle_free_order(order)
                    return OrderPayload(order_number=order.order_number, errors=[])
                # Route to the shopper-selected gateway. Empty / unknown /
                # disabled slug → default (stripe), so the live Stripe path
                # is unchanged when no method is picked.
                pi = create_payment_intent_for(order, input.payment_gateway)
                if not pi.get('success'):
                    # Force rollback by raising; the caller-level except
                    # converts this into a CHECKOUT_FAILED user message.
                    raise RuntimeError(
                        pi.get('error') or 'Payment provider could not issue a payment intent.'
                    )
                client_secret = pi.get('client_secret') or ''
                redirect_url = pi.get('approval_url') or ''
            return OrderPayload(
                order_number=order.order_number,
                payment_client_secret=client_secret,
                payment_redirect_url=redirect_url,
                errors=[],
            )
        except (NotSoldInCountry, CountryNeeded, DeliveryChoiceNeeded, SoldByQuote) as e:
            code = {DeliveryChoiceNeeded: 'DELIVERY_CHOICE', SoldByQuote: 'SOLD_BY_QUOTE'}.get(
                type(e), 'NOT_SOLD_IN_COUNTRY'
            )
            return OrderPayload(errors=[ErrorType(code=code, message=str(e))])
        except Exception as e:  # noqa: BLE001
            return OrderPayload(errors=[ErrorType(code='CHECKOUT_FAILED', message=str(e)[:300])])


def _shopper_answers(
    request, input: CompleteOrderInput, cart=None
) -> tuple[dict, ErrorType | None]:
    """The checkout-field answers to keep (core/checkout_fields.py), or why this
    shopper cannot place the order: no valid email, a guest while the store takes
    none (orders' ``allow_guest_checkout``), or a required answer missing."""
    from core import checkout_fields  # noqa: PLC0415
    from plugins.installed.orders.checkout_fields import guest_checkout_allowed  # noqa: PLC0415

    if not input.email or '@' not in input.email:
        return {}, ErrorType(code='INVALID_EMAIL', message='A valid email is required.')
    user = getattr(request, 'user', None)
    if not guest_checkout_allowed() and not getattr(user, 'is_authenticated', False):
        return {}, ErrorType(code='SIGN_IN_REQUIRED', message='Please sign in to check out.')
    answers, problems = checkout_fields.clean(input.checkout_fields or {}, user=user, cart=cart)
    if problems:
        return {}, ErrorType(code='CHECKOUT_FIELDS', message=' '.join(problems))
    return answers, None


# ── Staff-only order admin mutations ──────────────────────────────────────────


@strawberry.type
class OrderAdminResult:
    order_number: str
    status: str
    payment_status: str
    tracking_number: str
    error: str


def _serialize_order_admin(order, *, error: str = '') -> OrderAdminResult:
    return OrderAdminResult(
        order_number=order.order_number,
        status=order.status,
        payment_status=order.payment_status,
        tracking_number=order.tracking_number or '',
        error=error,
    )


def _err_admin(msg: str) -> OrderAdminResult:
    return OrderAdminResult(
        order_number='',
        status='',
        payment_status='',
        tracking_number='',
        error=msg,
    )


@strawberry.input
class MarkFulfilledInput:
    order_number: str


@strawberry.input
class MarkShippedInput:
    order_number: str
    tracking_number: str = ''


@strawberry.input
class CancelOrderInput:
    order_number: str
    reason: str = ''


@strawberry.input
class MarkRefundedInput:
    order_number: str
    reason: str = ''


@strawberry.type
class OrdersAdminMutationExtension:
    """Staff-only order admin mutations — fulfill / ship / cancel /
    mark refunded. Lives in a separate extension class so the public
    cart/checkout mutations stay obviously scoped to anonymous use.
    """

    @strawberry.mutation(
        description=(
            'Mark a processing order as fulfilled, recording one parcel with every unit '
            'still to send. Staff-only.'
        ),
    )
    def mark_order_fulfilled(
        self,
        info: strawberry.Info,
        input: MarkFulfilledInput,
    ) -> OrderAdminResult:
        err = _check_scope(info, ['orders.write'])
        if err:
            return _err_admin(err)
        from plugins.installed.orders.fulfilment import FulfilmentError, mark_order
        from plugins.installed.orders.models import Order

        order = Order.objects.filter(order_number=input.order_number).first()
        if order is None:
            return _err_admin(f'order {input.order_number!r} not found')
        try:
            mark_order(order, ship=False)
        except FulfilmentError as e:
            return _err_admin(str(e))
        return _serialize_order_admin(order)

    @strawberry.mutation(
        description=(
            'Mark an order as shipped (optionally with a tracking number), recording one '
            'parcel with every unit still to send. Staff-only.'
        ),
    )
    def mark_order_shipped(
        self,
        info: strawberry.Info,
        input: MarkShippedInput,
    ) -> OrderAdminResult:
        err = _check_scope(info, ['orders.write'])
        if err:
            return _err_admin(err)
        from plugins.installed.orders.fulfilment import FulfilmentError, mark_order
        from plugins.installed.orders.models import Order

        order = Order.objects.filter(order_number=input.order_number).first()
        if order is None:
            return _err_admin(f'order {input.order_number!r} not found')
        try:
            mark_order(order, ship=True, tracking_number=input.tracking_number or '')
        except FulfilmentError as e:
            return _err_admin(str(e))
        return _serialize_order_admin(order)

    @strawberry.mutation(
        description=(
            'Cancel an order that has not shipped. Its payment follows the store '
            'setting orders.staff_cancel_refund (kept, or paid back); a held card '
            'payment is released. Staff-only.'
        ),
    )
    def cancel_order(
        self,
        info: strawberry.Info,
        input: CancelOrderInput,
    ) -> OrderAdminResult:
        err = _check_scope(info, ['orders.cancel'])
        if err:
            return _err_admin(err)
        from plugins.installed.orders.cancellation import CancelRefused, cancel_with_refund
        from plugins.installed.orders.models import Order

        order = Order.objects.filter(order_number=input.order_number).first()
        if order is None:
            return _err_admin(f'order {input.order_number!r} not found')
        try:
            result = cancel_with_refund(order, reason=input.reason)
        except CancelRefused as e:
            return _err_admin(str(e))
        return _serialize_order_admin(result.order)

    @strawberry.mutation(
        description='Flag an order as refunded — manual, for refunds processed outside Morpheus. Staff-only.',
    )
    def mark_order_refunded(
        self,
        info: strawberry.Info,
        input: MarkRefundedInput,
    ) -> OrderAdminResult:
        err = _check_scope(info, ['orders.cancel'])
        if err:
            return _err_admin(err)
        from plugins.installed.orders.models import Order

        order = Order.objects.filter(order_number=input.order_number).first()
        if order is None:
            return _err_admin(f'order {input.order_number!r} not found')
        # Through the refund path (orders/refunds.py): PAYMENT_REFUNDED re-credits
        # gift cards and points and sends the refund email.
        from plugins.installed.orders.refunds import RefundService

        try:
            RefundService.record_external(order=order, notes=input.reason or '')
        except ValueError as e:
            return _err_admin(str(e))
        return _serialize_order_admin(Order.objects.get(pk=order.pk))


def _address_dict(addr: AddressInput) -> dict:
    return {
        'first_name': addr.first_name or '',
        'last_name': addr.last_name or '',
        'line1': addr.line1 or '',
        'line2': addr.line2 or '',
        'city': addr.city or '',
        'state': addr.state or '',
        'postal_code': addr.postal_code or '',
        'country': addr.country or '',
        'phone': addr.phone or '',
    }
