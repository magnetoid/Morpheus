"""Order + cart services."""

# ruff: noqa: PLC0415, PLR0912, PLR0915, S110, S112, I001
# - PLC0415: inline imports break a circular dep between orders ↔ promotions
#   / gift_cards / audit / marketing. Refactoring is out-of-scope here.
# - PLR0912 / PLR0915: create_from_cart() is large by necessity — it's the
#   atomic boundary for the entire cart→order transition. Splitting it
#   would require staged transactions with new failure modes.
# - S110 / S112: defensive try/except/pass around audit + gift-card redeem
#   is deliberate — these must never break order creation.
from __future__ import annotations

import logging
from decimal import Decimal
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.db import transaction
from djmoney.money import Money

from core.pricing import apply_price_filter
from core.quote_only import refuse as refuse_by_quote
from core.sale_countries import CountryNeeded, NotSoldInCountry, check_line
from core.utils.countries import normalise_country
from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.orders.models import (
    Cart,
    CartItem,
    Order,
    OrderItem,
    clean_delivery_estimate,
)

logger = logging.getLogger('morpheus.orders')


def _is_prelaunch_preview(product) -> bool:
    """A noindex product while the store sells no noindex product (pre-launch).

    The setting is read fresh: the config cache is per process, and the
    merchant flips it in one worker. Only a noindex product pays for the read.
    """
    if not getattr(product, 'noindex', False):
        return False
    from plugins.registry import app_registry

    orders = app_registry.get('orders')
    if orders is None:
        return False
    orders.invalidate_config_cache()
    return bool(orders.get_config_value('prelaunch_noindex_not_for_sale', False))


class DeliveryChoiceNeeded(ValueError):
    """An order that ships names no delivery choice the store prices for its address."""


class CouponNoLongerValid(ValueError):
    """Raised at capture time when a coupon's usage limit is reached, so the
    order rolls back instead of shipping the discount without recording a use
    (the concurrent-checkout race that let a limit-1 coupon apply twice)."""


class GiftCardRedeemFailed(ValueError):
    """Raised when a gift card fails to redeem at checkout (expired/disabled/
    spent, or a balance race). The discount is already in order.total, so we
    roll the order back rather than charge the discounted amount and eat the
    card. (Order has no metadata field — the old 'flag it and let the caller
    refuse' path silently no-op'd because the flag write always failed.)"""


class StoreCreditRedeemFailed(ValueError):
    """Raised when store credit can't be debited at checkout (a balance race).
    The credit is already in order.total, so the order is rolled back."""


class LoyaltyRedeemFailed(ValueError):
    """Raised when a loyalty-points redemption fails at checkout (balance
    race). Like the gift-card case, the points discount is already baked into
    order.total, so we roll the order back rather than charge the discounted
    amount without debiting the ledger."""


# Canonical "this order represents a completed purchase" status set — the single
# source of truth for recommendation / analytics / co-purchase consumers, which
# otherwise hardcoded divergent sets (personalisation referenced the non-existent
# 'paid'/'completed', silently under-counting). Excludes pending/cancelled/refunded.
PAID_STATUSES = (
    'confirmed',
    'processing',
    'partially_fulfilled',
    'fulfilled',
    'shipped',
    'delivered',
)


def paid_order_items_qs():
    """OrderItems from orders that represent a completed purchase (see PAID_STATUSES)."""
    return OrderItem.objects.filter(order__status__in=PAID_STATUSES)


class CartService:
    @classmethod
    def get_or_create_cart(cls, session_key: str = '', customer=None) -> Cart:
        if customer:
            cart, _ = Cart.objects.get_or_create(customer=customer)
        else:
            cart, _ = Cart.objects.get_or_create(session_key=session_key, customer=None)
        return cart

    @classmethod
    def add_item(
        cls,
        cart: Cart,
        product_id: str,
        quantity: int = 1,
        variant_id: str | None = None,
        currency: str | None = None,
        connection_country: str = '',
    ) -> CartItem:
        """Add a line item, picking the buyer-currency override if available.

        ``currency`` is the visitor's chosen display currency (resolved upstream
        from session/?currency=). When the product or variant has a
        ``localized_prices[currency]`` override we use that; otherwise we
        fall back to the default ``MoneyField`` price.

        Refuses to add inactive / archived products and zero-or-negative
        quantities — better to surface the error here than have checkout
        fail downstream.
        """
        if quantity is None or int(quantity) < 1:
            raise ValueError('Quantity must be at least 1.')
        product = Product.objects.get(id=product_id)
        if getattr(product, 'status', 'active') != 'active':
            raise ValueError('Product is not available.')
        if product.product_type == 'service':
            # A booking listing's product: it has dates, guests and a host, so it is
            # booked on its own page, never bought from a cart.
            raise ValueError('This is booked on its own page, not added to a cart.')
        if _is_prelaunch_preview(product):
            raise ValueError('This product is not available to buy yet.')
        refuse_by_quote(product)
        variant = None
        if variant_id:
            # Another product's variant would be sold under this product's rules.
            variant = ProductVariant.objects.filter(id=variant_id, product=product).first()
            if variant is None:
                raise ValueError('Variant is not available.')
        if variant is not None and not getattr(variant, 'is_active', True):
            raise ValueError('Variant is not available.')
        if variant is None and product.is_free:
            # A given-away line must name its copy: a download is delivered and a
            # printed copy shipped by its edition, never by the book.
            editions = [v for v in product.variants.all() if v.is_active]
            if len(editions) != 1:
                raise ValueError('Choose a format first.')
            variant = editions[0]
        target = variant or product
        ships = bool(getattr(target, 'requires_shipping', True))
        if not ships:
            # A download is refused here when the shopper connects from a country its
            # rule forbids; a parcel is judged at checkout, by where it goes.
            check_line(product=product, ships=False, connection=connection_country)
        unit_price = _resolve_unit_price(
            target, currency, fallback=product, customer=getattr(cart, 'customer', None)
        )
        # A price of 0 means the merchant has not priced it yet (18 such products
        # were buyable for nothing on a live store) — not for sale until it is.
        # The one exception is a copy the merchant gives away on purpose
        # (``is_free``): a download priced 0, or a printed copy where the store
        # gives print away.
        free = bool(getattr(target, 'is_free', False))
        if unit_price.amount < 0 or (unit_price.amount == 0 and not free):
            raise ValueError('This product is not available to buy yet.')

        # Single-currency cart invariant. calculate_cart_breakdown sums the
        # subtotal against the FIRST line's currency label, so a cart mixing
        # currencies (reachable when two adds resolve different currencies)
        # would mis-total silently. Reject the mixing add rather than form that
        # state — callers already treat a ValueError here as an add failure.
        other_currency = (
            cart.items.exclude(unit_price_currency=str(unit_price.currency))
            .values_list('unit_price_currency', flat=True)
            .first()
        )
        if other_currency:
            raise ValueError(
                f'Cart already holds items in {other_currency}; cannot add a '
                f'{unit_price.currency} item — one currency per cart.'
            )

        # Real-time stock reservation (sprint priority #2).
        # Hold the units in Redis with a TTL so another customer can't
        # race to grab the last unit between cart-add and checkout.
        # Failure of the reservation layer must not break cart-add —
        # the DB-side reserve_for_order at checkout is the actual
        # correctness boundary.
        # Real-time stock reservation only fires for variants that are
        # actually inventoried. Digital + virtual variants and any
        # product where the merchant opted out of inventory tracking
        # have no StockLevel rows; running reservation against them
        # returns "0 left" and blocks the cart-add. The DB-side
        # reserve_for_order() at checkout is still the correctness
        # boundary — this is just the CRO-time hold.
        should_reserve = variant is not None and _is_inventoried(product, variant)
        if should_reserve:
            try:
                from plugins.installed.inventory.cart_reservations import (  # noqa: PLC0415
                    reserve as _reserve_stock,
                )

                result = _reserve_stock(
                    variant_id=str(variant.id),
                    cart_id=str(cart.id),
                    quantity=int(quantity),
                )
                if not result.ok:
                    raise ValueError(
                        f'Only {result.available} left in stock — others are checking out.'
                    )
            except ValueError:
                raise
            except Exception:  # noqa: BLE001 — reservation is best-effort
                logger.exception('cart_reservations: reserve raised; allowing cart-add through')

        if getattr(product, 'product_type', '') == 'bundle':
            _check_bundle_stock(cart, product, variant, int(quantity))

        item, created = CartItem.objects.get_or_create(
            cart=cart,
            product=product,
            variant=variant,
            defaults={'quantity': quantity, 'unit_price': unit_price},
        )
        if not created:
            item.quantity += quantity
            item.save(update_fields=['quantity'])
        return item


def reprice_for_customer(cart: Cart, customer) -> None:
    """Give the lines a guest added the price ``customer`` is shown once signed in.

    Only a line that still holds the public price changes: any other price was
    agreed or set some other way, and stays.
    """
    for item in cart.items.select_related('product', 'variant__product'):
        target = item.variant or item.product
        # None first: the price add_item gives a cart with no chosen currency.
        for currency in (None, str(item.unit_price.currency)):
            if _resolve_unit_price(target, currency, fallback=item.product) != item.unit_price:
                continue
            price = _resolve_unit_price(target, currency, fallback=item.product, customer=customer)
            if price != item.unit_price:
                item.unit_price = price
                item.save(update_fields=['unit_price', 'unit_price_currency'])
            break


@transaction.atomic
def merge_carts(*, source_cart: Cart, target_cart: Cart) -> Cart:
    """Move items from ``source_cart`` into ``target_cart`` and delete the source.

    When the target already has a line with the same product+variant,
    quantities are summed (the unique_together on CartItem otherwise
    blocks a naive reparent). The source cart is deleted at the end.

    Returns the (possibly mutated) target cart.
    """
    if source_cart.pk == target_cart.pk:
        return target_cart

    for item in source_cart.items.all():
        existing = target_cart.items.filter(
            product=item.product,
            variant=item.variant,
        ).first()
        if existing is None:
            item.cart = target_cart
            item.save(update_fields=['cart'])
        else:
            existing.quantity = existing.quantity + item.quantity
            existing.save(update_fields=['quantity'])
            item.delete()

    source_cart.delete()
    return target_cart


def line_ships(item) -> bool:
    """Whether a cart or order line goes out in a parcel: the variant's
    ``requires_shipping`` overrides the product's, and a line whose product is
    gone counts as shipping. Checkout reads it to skip the address step and to
    leave cash on delivery out for a download."""
    target = item.variant if getattr(item, 'variant', None) is not None else item.product
    return bool(getattr(target, 'requires_shipping', True))


def address_country(address) -> str:
    """The two-letter country of an address dict, or ''."""
    return normalise_country((address or {}).get('country', '')) if address else ''


def _coded(address):
    """The address with its country as a code ('United Kingdom' → 'GB'), the form zones
    and tax regions compare; one that cannot be read stays as it was written."""
    code = address_country(address)
    return {**address, 'country': code} if code else address


def delivery_options(cart, address) -> list[dict] | None:
    """The delivery choices an order to this address picks from, [] when none can be
    priced, or None when the store prices none there (its standard delivery is free)."""
    return hook_registry.filter(
        MorpheusEvents.CHECKOUT_SHIPPING_RATES,
        None,
        cart=cart,
        address=_coded(address) or {},
        for_order=True,
    )


def _check_delivery_choice(cart, items, address, rate_id: str, breakdown: dict) -> None:
    """Refuse an order that ships and whose delivery nobody priced: it would go for free.

    The choice comes from the caller, so an empty one and the checkout's own words for
    free delivery count only where the store has no rates to choose from."""
    if not any(line_ships(it) for it in items):
        return
    unpriced = (breakdown.get('meta') or {}).get('shipping_unpriced')
    if rate_id and not unpriced:
        return
    if rate_id not in ('', 'standard', 'no-shipping'):
        raise DeliveryChoiceNeeded(
            'That delivery option is no longer available. Please choose again.'
        )
    options = delivery_options(cart, address)
    if options is None:
        return
    if options:
        raise DeliveryChoiceNeeded('Please choose a delivery option for this address.')
    raise DeliveryChoiceNeeded(
        'We could not get a delivery price for this address. Check the country and postcode.'
    )


def check_sale_countries(
    items,
    *,
    shipping_address=None,
    billing_address=None,
    stated_country: str = '',
    connection: str = '',
) -> None:
    """Refuse lines a product's rule does not sell to this buyer (core/sale_countries.py):
    a line that ships by its shipping country, a download by the address country (else the
    stated one) and the connection's. Raises NotSoldInCountry or CountryNeeded."""
    ship_to = address_country(shipping_address)
    own = ship_to or address_country(billing_address)
    stated = normalise_country(stated_country)
    for item in items:
        product = getattr(item, 'product', None)
        if product is None and getattr(item, 'variant', None) is not None:
            product = item.variant.product
        if product is None:
            continue
        ships = line_ships(item)
        check_line(
            product=product,
            ships=ships,
            address_country=ship_to if ships else own,
            stated_country=stated,
            connection=connection,
            require_country=True,
        )


def _check_bundle_stock(cart, product, variant, quantity: int) -> None:
    """Refuse more of a bundle than its components cover. A bundle holds no stock
    of its own, so the cart's stock hold skips it; checkout's reservation is still
    the boundary, this only says so before the shopper gets there."""
    try:
        from plugins.installed.inventory.services import bundles_left  # noqa: PLC0415

        left = bundles_left(product)
    except Exception:  # noqa: BLE001 — without the inventory app nothing is counted
        logger.debug('bundle stock check skipped', exc_info=True)
        return
    if left is None:
        return
    held = sum(
        cart.items.filter(product=product, variant=variant).values_list('quantity', flat=True)
    )
    if held + quantity > left:
        if left <= 0:
            raise ValueError('This bundle is sold out.')
        raise ValueError(f'Only {left} of this bundle can be sold now.')


def _is_inventoried(product, variant) -> bool:
    """True when this product/variant tracks physical stock and should
    therefore go through cart-time Redis reservation.

    Returns False (skip reservation) when:
      - the product is digital, virtual, or bundle;
      - the product or variant doesn't require shipping;
      - the variant's variant_type is digital, audiobook, or virtual;
      - the merchant turned track_inventory off on the product;
      - the variant takes backorders (it is sold when none is left).

    The DB-side reserve_for_order at checkout is still the correctness
    boundary for everything that DOES track inventory.
    """
    if getattr(product, 'product_type', 'simple') in ('digital', 'bundle'):
        return False
    if getattr(product, 'track_inventory', True) is False:
        return False
    if getattr(product, 'requires_shipping', True) is False:
        return False
    variant_type = getattr(variant, 'variant_type', 'physical')
    if variant_type in ('digital', 'audiobook', 'virtual'):
        return False
    if getattr(variant, 'inventory_policy', 'deny') == 'continue':
        return False
    return getattr(variant, 'requires_shipping', True) is not False


def _resolve_unit_price(target, currency: str | None, *, fallback, customer=None) -> Money:
    """Return a ``Money`` honoring ``target.localized_prices[currency]``
    when present, else the default MoneyField price — then let the
    ``PRODUCT_CALCULATE_PRICE`` filter adjust it.

    A copy given away (``ProductVariant.is_free``) costs 0 in every currency: the
    product's own per-currency prices are the book's, not the copy's."""
    variant = target if target is not fallback else None

    def ruled(price: Money) -> Money:
        return apply_price_filter(price, product=fallback, customer=customer, variant=variant)

    if getattr(target, 'is_free', False):
        price = getattr(target, 'effective_price', None)  # Money(0) is falsy
        if price is None:
            price = target.price
        code = (currency or str(price.currency)).upper()
        return ruled(Money(0, code))
    default_price = (
        target.effective_price if hasattr(target, 'effective_price') else target.price
    ) or fallback.price

    if not currency:
        return ruled(default_price)

    overrides = getattr(target, 'localized_prices', None) or {}
    raw = overrides.get(currency) or overrides.get(currency.upper())
    if raw is None and target is not fallback:
        # Variant override missing — try the parent product's overrides.
        overrides = getattr(fallback, 'localized_prices', None) or {}
        raw = overrides.get(currency) or overrides.get(currency.upper())
    if raw is None:
        return ruled(default_price)
    try:
        localized = Money(Decimal(str(raw)), currency.upper())
    except Exception:  # noqa: BLE001 — bad data shouldn't break checkout
        logger.warning('orders: malformed localized_prices entry %r=%r', currency, raw)
        return ruled(default_price)
    return ruled(localized)


def _add_gift_lines(order, breakdown: dict, currency: str, buyer: dict) -> None:
    """The free lines a promotion gave (``meta['gift_lines']``, from the
    promotions app's cart step), added at no charge before the order reserves
    its stock, so a gift is reserved and shipped like any other line. A gift that may
    not be sold to this ``buyer`` (check_sale_countries) is left out: it never costs
    the shopper their order."""
    from plugins.installed.catalog.models import Product, ProductVariant

    for gift in (breakdown.get('meta') or {}).get('gift_lines') or []:
        product = Product.objects.filter(pk=gift.get('product_id') or None).first()
        if product is None:
            continue
        variant = None
        if gift.get('variant_id'):
            variant = ProductVariant.objects.filter(pk=gift['variant_id'], product=product).first()
        try:
            check_sale_countries([SimpleNamespace(product=product, variant=variant)], **buyer)
        except (NotSoldInCountry, CountryNeeded) as refused:
            logger.info('order %s: gift left out: %s', order.order_number, refused)
            continue
        quantity = max(1, int(gift.get('quantity') or 1))
        OrderItem.objects.create(
            order=order,
            product=product,
            variant=variant,
            product_name=product.name,
            variant_name=variant.name if variant else '',
            sku=variant.sku if variant else product.sku,
            quantity=quantity,
            unit_price=Money(Decimal('0'), currency),
            total_price=Money(Decimal('0'), currency),
        )


def _order_metadata(visitor_id: str, breakdown: dict, consent: dict | None = None) -> dict:
    """Order metadata, including any named charges the breakdown added on top
    of the priced lines (``Order.extra_lines``), so a receipt adds up."""
    metadata = {'visitor_id': visitor_id} if visitor_id else {}
    if consent is not None:
        # The shopper's choice at checkout; every server-side send reads it back
        # (core/consent.py) because a payment webhook has no visitor to ask.
        metadata['consent'] = dict(consent)
    extras = []
    for extra in breakdown.get('extras') or []:
        try:
            amount = Decimal(str(extra['amount'])).quantize(Decimal('0.01'))
        except (KeyError, TypeError, ArithmeticError):
            continue
        if extra.get('label') and amount:
            extras.append({'label': str(extra['label']), 'amount': str(amount)})
    if extras:
        metadata['extras'] = extras
    tax_lines = []
    for line in (breakdown.get('meta') or {}).get('tax_lines') or []:
        try:
            amount = Decimal(str(line['amount'])).quantize(Decimal('0.01'))
        except (KeyError, TypeError, ArithmeticError):
            continue
        if line.get('label'):
            tax_lines.append({'label': str(line['label']), 'amount': str(amount)})
    if tax_lines:
        # The rates behind tax_total, for the invoice (Order.tax_lines).
        metadata['tax_lines'] = tax_lines
    included = []
    for line in (breakdown.get('meta') or {}).get('tax_included') or []:
        try:
            amount = Decimal(str(line['amount'])).quantize(Decimal('0.01'))
        except (KeyError, TypeError, ArithmeticError):
            continue
        if line.get('label') and amount:
            included.append({'label': str(line['label']), 'amount': str(amount)})
    if included:
        # Tax already inside the prices (Order.tax_included_lines).
        metadata['tax_included'] = included
    estimate = clean_delivery_estimate((breakdown.get('meta') or {}).get('delivery_estimate'))
    if estimate:
        # The delivery estimate the shopper chose (Order.delivery_estimate).
        metadata['delivery_estimate'] = estimate
    gifts = [
        {
            'product_id': str(g.get('product_id') or ''),
            'name': str(g.get('name') or ''),
            'promotion': str(g.get('promotion_name') or ''),
        }
        for g in (breakdown.get('meta') or {}).get('gift_lines') or []
        if g.get('product_id')
    ]
    if gifts:
        # Which $0 lines are a promotion's gift, for the timeline and returns.
        metadata['gift_lines'] = gifts
    store_credit = (breakdown.get('meta') or {}).get('store_credit') or {}
    if store_credit.get('amount'):
        # Read back on cancel / refund to re-credit what was spent.
        metadata['store_credit_used'] = str(store_credit['amount'])
    return metadata


class OrderService:
    @classmethod
    def calculate_cart_breakdown(
        cls,
        *,
        cart: Cart,
        address: dict | None = None,
        billing_address: dict | None = None,
        shipping_rate_id: str = '',
    ) -> dict:
        if not cart.items.exists():
            return {
                'currency': 'USD',
                'subtotal': Money(Decimal('0'), 'USD'),
                'shipping': Money(Decimal('0'), 'USD'),
                'tax': Money(Decimal('0'), 'USD'),
                'discount': Money(Decimal('0'), 'USD'),
                'total': Money(Decimal('0'), 'USD'),
                'meta': {},
            }

        items = list(cart.items.select_related('product', 'variant').all())
        address, billing_address = _coded(address), _coded(billing_address)
        currency = str(items[0].unit_price.currency)
        subtotal = Money(
            sum((Decimal(it.unit_price.amount) * it.quantity for it in items), Decimal('0')),
            currency,
        )

        breakdown = {
            'currency': currency,
            'subtotal': subtotal,
            'shipping': Money(Decimal('0'), currency),
            'tax': Money(Decimal('0'), currency),
            'discount': Money(Decimal('0'), currency),
            'total': subtotal,
            'meta': {},
        }

        coupon_code = getattr(getattr(cart, 'coupon', None), 'code', '') or ''

        try:
            adjusted = hook_registry.filter(
                MorpheusEvents.CART_CALCULATE_BREAKDOWN,
                value=breakdown,
                cart=cart,
                address=(address or {}),
                billing_address=(billing_address or {}),
                shipping_rate_id=(shipping_rate_id or ''),
                coupon=coupon_code or None,
                channel=None,
                customer=cart.customer,
            )
            if isinstance(adjusted, dict):
                breakdown = adjusted
        except Exception as e:  # noqa: BLE001
            logger.warning('cart.calculate_breakdown filter error: %s', e, exc_info=True)

        def _m(key: str) -> Money:
            v = breakdown.get(key)
            if isinstance(v, Money):
                return v
            return Money(Decimal('0'), currency)

        subtotal_m = _m('subtotal')
        shipping_m = _m('shipping')
        tax_m = _m('tax')
        discount_m = _m('discount')
        total_m = breakdown.get('total')
        if not isinstance(total_m, Money):
            total_m = subtotal_m + shipping_m + tax_m - discount_m
        if total_m.amount < 0:
            total_m = Money(Decimal('0'), currency)

        breakdown['subtotal'] = subtotal_m
        breakdown['shipping'] = shipping_m
        breakdown['tax'] = tax_m
        breakdown['discount'] = discount_m
        breakdown['total'] = total_m
        breakdown['currency'] = currency
        breakdown.setdefault('meta', {})

        return breakdown

    @classmethod
    @transaction.atomic
    def create_from_cart(
        cls,
        cart: Cart,
        email: str,
        shipping_address: dict,
        billing_address: dict,
        *,
        visitor_id: str = '',
        consent: dict | None = None,
        checkout_fields: dict | None = None,
        connection_country: str = '',
    ) -> Order:
        """``checkout_fields`` are the answers ``completeOrder`` kept after
        ``core.checkout_fields.clean`` (a note, a gift message, the terms tick)."""
        if not cart.items.exists():
            raise ValueError('Cannot place an order from an empty cart.')
        shipping_address, billing_address = _coded(shipping_address), _coded(billing_address)

        items = list(cart.items.select_related('product', 'variant').all())
        # A cart filled before the store went pre-launch can still hold one.
        previews = [it.product.name for it in items if _is_prelaunch_preview(it.product)]
        if previews:
            raise ValueError(f'Not available to buy yet: {", ".join(previews)}.')
        # A line added before its product was marked "sold by quote" (core/quote_only.py).
        for it in items:
            refuse_by_quote(it.product)
        buyer = {
            'shipping_address': shipping_address,
            'billing_address': billing_address,
            'stated_country': str((checkout_fields or {}).get('buyer_country') or ''),
            'connection': connection_country,
        }
        check_sale_countries(items, **buyer)
        currency = str(items[0].unit_price.currency)
        subtotal = Money(
            sum((Decimal(it.unit_price.amount) * it.quantity for it in items), Decimal('0')),
            currency,
        )

        shipping_rate_id = str((cart.metadata or {}).get('shipping_rate_id') or '')
        breakdown = cls.calculate_cart_breakdown(
            cart=cart,
            address=shipping_address,
            billing_address=billing_address,
            shipping_rate_id=shipping_rate_id,
        )

        _check_delivery_choice(cart, items, shipping_address, shipping_rate_id, breakdown)

        tax_total = breakdown['tax']
        shipping_total = breakdown['shipping']
        discount_total = breakdown['discount']
        final_total = breakdown['total']

        coupon_code = getattr(getattr(cart, 'coupon', None), 'code', '') or ''
        shipping_method = str((breakdown.get('meta') or {}).get('shipping_rate_name') or '')
        source = 'web'
        affiliate_code = ''
        if isinstance(shipping_address, dict):
            affiliate_code = str(shipping_address.get('affiliate_code') or '')
        if affiliate_code:
            source = f'affiliate:{affiliate_code}'

        from plugins.installed.orders.checkout_fields import order_fields  # noqa: PLC0415

        customer_notes, answers_metadata = order_fields(checkout_fields)
        metadata = _order_metadata(visitor_id, breakdown, consent)
        metadata.update(answers_metadata)

        order = Order.objects.create(
            customer=cart.customer,
            email=email,
            customer_notes=customer_notes,
            shipping_address=shipping_address,
            billing_address=billing_address,
            subtotal=subtotal,
            tax_total=tax_total,
            shipping_total=shipping_total,
            discount_total=discount_total,
            total=final_total,
            coupon_code=coupon_code,
            shipping_method=shipping_method,
            source=source,
            # Anonymous attribution (autopilot-plan follow-up): experiments'
            # ORDER_PLACED handler reads metadata['visitor_id'] to credit
            # `v:` assignments — without it, anonymous conversions are lost.
            metadata=metadata,
        )

        for cart_item in items:
            OrderItem.objects.create(
                order=order,
                product=cart_item.product,
                variant=cart_item.variant,
                product_name=cart_item.product.name,
                variant_name=cart_item.variant.name if cart_item.variant else '',
                sku=cart_item.variant.sku if cart_item.variant else cart_item.product.sku,
                quantity=cart_item.quantity,
                unit_price=cart_item.unit_price,
                total_price=cart_item.total_price,
            )
        _add_gift_lines(order, breakdown, currency, buyer)

        try:
            meta = breakdown.get('meta') or {}

            applied_promos = meta.get('applied_promotions') or []
            if applied_promos:
                from plugins.installed.promotions.services import (
                    AppliedPromotion,
                    record_application,
                )

                for p in applied_promos:
                    try:
                        ap = AppliedPromotion(
                            promotion_id=str(p.get('promotion_id') or ''),
                            promotion_name=str(p.get('promotion_name') or ''),
                            rule_id=str(p.get('rule_id') or '') or None,
                            discount_amount=Decimal(str(p.get('discount_amount') or '0')),
                            free_shipping=bool(p.get('free_shipping')),
                            gift_product_id=str(p.get('gift_product_id') or '') or None,
                            note=str(p.get('note') or ''),
                        )
                        record_application(
                            ap,
                            order_id=str(order.id),
                            customer_id=str(order.customer_id or ''),
                            currency=currency,
                        )
                    except Exception:  # noqa: BLE001
                        continue

            if cart.coupon_id:
                from django.db.models import F
                from plugins.installed.marketing.models import CouponUsage, Coupon

                coupon_meta = meta.get('coupon') or {}
                coupon_discount = Decimal(str(coupon_meta.get('discount_amount') or '0'))
                # A free-shipping code saves no merchandise amount but is still
                # a use: until v0.150.0 its limits were never counted.
                if coupon_discount > 0 or coupon_meta.get('free_shipping'):
                    # Lock the Coupon row so two concurrent checkouts can't
                    # both bypass `usage_limit` (each would otherwise read
                    # times_used=N, both apply, both increment).
                    locked = Coupon.objects.select_for_update().filter(id=cart.coupon_id).first()
                    over_global = locked is None or (
                        locked.usage_limit and locked.times_used >= locked.usage_limit
                    )
                    over_per_customer = False
                    if locked is not None and order.customer_id and locked.usage_limit_per_customer:
                        used_by_customer = (
                            CouponUsage.objects.filter(
                                coupon_id=cart.coupon_id, customer_id=order.customer_id
                            )
                            .exclude(order=order)
                            .count()
                        )
                        over_per_customer = used_by_customer >= locked.usage_limit_per_customer
                    if over_global or over_per_customer:
                        # The discount is already baked into order.total. If the
                        # limit was reached (a concurrent checkout raced us), we
                        # must NOT charge the discounted amount without recording
                        # a use — roll back and make the shopper retry. Raising a
                        # dedicated type so the broad except below re-raises it.
                        raise CouponNoLongerValid(
                            'This coupon is no longer valid (usage limit reached). '
                            'Please remove it and try again.'
                        )
                    if order.customer_id:
                        _, created = CouponUsage.objects.get_or_create(
                            coupon_id=cart.coupon_id,
                            customer_id=order.customer_id,
                            order=order,
                            defaults={'discount_amount': Money(coupon_discount, currency)},
                        )
                        if created:
                            Coupon.objects.filter(id=cart.coupon_id).update(
                                times_used=F('times_used') + 1,
                            )
                    else:
                        Coupon.objects.filter(id=cart.coupon_id).update(
                            times_used=F('times_used') + 1,
                        )
        except CouponNoLongerValid:
            raise
        except Exception as e:  # noqa: BLE001
            logger.warning('orders: promotions/coupon recording failed: %s', e)

        # Redeem the applied gift card. The cart's gift-card discount is
        # already baked into `order.total` at this point; a redeem failure
        # (card disabled / expired / insufficient balance race) means the
        # customer is about to be charged a discounted amount without us
        # actually consuming a gift card — so we abort the order (raise, which
        # rolls back this atomic block) rather than let the merchant eat the
        # card. The narrow except only catches the redeem's own failure modes.
        gift_card_meta = (breakdown.get('meta') or {}).get('gift_card') or {}
        if gift_card_meta and getattr(cart, 'gift_card_id', None):
            try:
                from plugins.installed.gift_cards.services import redeem as gc_redeem

                applied_amount = Money(
                    Decimal(str(gift_card_meta.get('amount') or '0')),
                    currency,
                )
                if applied_amount.amount > 0:
                    gc_redeem(
                        code=gift_card_meta.get('code') or '',
                        amount=applied_amount,
                        reference=order.order_number,
                        actor=cart.customer,
                    )
            except (ValueError, LookupError, ImportError) as e:
                # The redeem failed but the discount is already baked into
                # order.total. Abort the whole order (rolls back this atomic
                # block) rather than charge the discounted amount without
                # consuming a card. The shopper retries with a re-validated cart.
                logger.warning(
                    'orders: gift-card redeem failed for order %s: %s',
                    order.order_number,
                    e,
                    exc_info=True,
                )
                raise GiftCardRedeemFailed(
                    'Your gift card could not be applied (it may be expired, '
                    'disabled, or already spent). Please review your cart and try again.'
                ) from e

        # Debit redeemed loyalty points. Same contract as the gift card above:
        # the breakdown hook already baked the points discount into order.total
        # and stashed the (capped) spend in meta['loyalty_points'], so a debit
        # failure means charging the discounted total without consuming the
        # points — abort (raise → rolls back this atomic block). Disable-safe:
        # a disabled loyalty plugin's breakdown hook never fires, so the meta
        # key is absent and this block is skipped. Idempotent debit tolerates a
        # checkout retry.
        loyalty_meta = (breakdown.get('meta') or {}).get('loyalty_points') or {}
        if loyalty_meta and cart.customer_id:
            try:
                from plugins.installed.loyalty_points.services_redeem import (
                    redeem_points_for_order,
                )

                points = int(loyalty_meta.get('points') or 0)
                if points > 0:
                    redeem_points_for_order(cart.customer, points, order=order)
            except (ValueError, ImportError) as e:
                logger.warning(
                    'orders: loyalty redeem failed for order %s: %s',
                    order.order_number,
                    e,
                    exc_info=True,
                )
                raise LoyaltyRedeemFailed(
                    'Your points could not be applied. Please review your cart and try again.'
                ) from e

        # Debit store credit — same contract as the gift card and points above:
        # the discount is already in order.total, so a failed debit aborts.
        store_credit_meta = (breakdown.get('meta') or {}).get('store_credit') or {}
        if store_credit_meta and cart.customer_id:
            from plugins.installed.orders import store_credit

            applied = Money(Decimal(str(store_credit_meta.get('amount') or '0')), currency)
            if applied.amount > 0:
                try:
                    store_credit.redeem(
                        cart.customer,
                        amount=applied,
                        reference=order.order_number,
                        note='Applied at checkout',
                    )
                except ValueError as e:
                    logger.warning(
                        'orders: store credit debit failed for order %s: %s',
                        order.order_number,
                        e,
                    )
                    raise StoreCreditRedeemFailed(
                        'Your store credit could not be applied. Please review your cart '
                        'and try again.'
                    ) from e

        # Eco impact: record the plant-a-tree pledge when the shopper opted in.
        # meta['eco_impact'] is present only when eco_impact's breakdown
        # subscriber fired, so a disabled/absent plugin skips this. Fail-soft —
        # a small optional offset must never break an otherwise-paid order.
        eco_meta = (breakdown.get('meta') or {}).get('eco_impact') or {}
        if eco_meta:
            try:
                from plugins.installed.eco_impact.services import record_pledge

                record_pledge(
                    order,
                    trees=int(eco_meta.get('trees') or 1),
                    amount=eco_meta.get('amount') or 0,
                    currency=str(breakdown.get('currency') or 'USD'),
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    'orders: eco pledge record failed for order %s: %s',
                    order.order_number,
                    e,
                    exc_info=True,
                )

        cart.items.all().delete()
        if (
            cart.coupon_id
            or getattr(cart, 'gift_card_id', None)
            or (cart.metadata or {}).get('shipping_rate_id')
        ):
            cart.coupon = None
            cart.gift_card = None
            cart.metadata = {
                k: v for k, v in (cart.metadata or {}).items() if k != 'shipping_rate_id'
            }
            cart.save(update_fields=['coupon', 'gift_card', 'metadata', 'updated_at'])

        # Hard stock gate — reserve inventory INSIDE this transaction so a
        # short-stock order rolls back before it can be returned to the caller
        # and charged. Fired as a raise_errors filter because the plain
        # ORDER_PLACED bus swallows handler exceptions (which is exactly why the
        # reservation used to be unenforceable → two concurrent checkouts of the
        # last unit could both succeed and both be charged). No inventory plugin
        # → no subscriber → value passes through and the order proceeds.
        hook_registry.filter(
            MorpheusEvents.ORDER_RESERVE_STOCK, value=0, order=order, raise_errors=True
        )

        # The DB reservation above now owns these units, so drop the Redis
        # cart-hold taken at add-to-cart — otherwise the same stock is held
        # twice until the hold's TTL lapses, and `_available()` under-reports
        # for every completed checkout. The ACP path already did this
        # (agentic_checkout/views.py); the web path never did. Fail-soft: the
        # hold expires on its own, and an order must never fail over cleanup.
        try:
            from plugins.installed.inventory.cart_reservations import release_cart

            release_cart(str(cart.id))
        except Exception:  # noqa: BLE001
            logger.debug('orders: cart-hold release skipped', exc_info=True)

        hook_registry.fire(MorpheusEvents.ORDER_PLACED, order=order)
        return order

    @classmethod
    def confirm_order(cls, order: Order) -> None:
        order.confirm()  # FSM transition; raises if not in `pending`
        order.save()
        hook_registry.fire(MorpheusEvents.ORDER_CONFIRMED, order=order)


def merge_session_cart_on_login(request, user) -> None:
    """Reconcile the anonymous-session cart with the customer's cart.

    Runs on CUSTOMER_LOGIN (see OrdersPlugin.on_customer_login). Cart has no
    ``status`` field — there's at most one (customer,) cart per user today,
    so we just match on ``customer=user``. Both lookups use ``.first()``
    because neither side is guaranteed to exist.
    """
    from plugins.installed.orders import cart_tokens  # noqa: PLC0415
    from plugins.installed.orders.models import Cart  # noqa: PLC0415

    # A headless shop signs in with its anonymous cart named by X-Cart-Token (R12).
    session_cart = None
    token_cart_id = cart_tokens.header_cart_id(request)
    if token_cart_id:
        session_cart = Cart.objects.filter(id=token_cart_id, customer=None).first()
    session = getattr(request, 'session', None)
    reads = callable(getattr(session, 'get', None))
    if session_cart is None and reads:
        # The cart the session names. Django gives the session a new key at sign-in
        # (before this runs), so the key the cart was made under no longer matches;
        # the session's own data survives the change.
        named = str(session.get('cart_id') or '')
        if named:
            try:
                session_cart = Cart.objects.filter(id=named, customer=None).first()
            except (ValueError, ValidationError):
                session_cart = None
    if session_cart is None:
        session_key = getattr(session, 'session_key', '') or ''
        if not session_key:
            return
        session_cart = Cart.objects.filter(session_key=session_key, customer=None).first()
    if session_cart is None:
        return

    reprice_for_customer(session_cart, user)
    customer_cart = Cart.objects.filter(customer=user).first()

    if customer_cart is None:
        # No existing customer cart — adopt the session cart wholesale.
        session_cart.customer = user
        session_cart.session_key = ''
        session_cart.save(update_fields=['customer', 'session_key', 'updated_at'])
        return

    if session_cart.pk == customer_cart.pk:
        return

    merge_carts(source_cart=session_cart, target_cart=customer_cart)
    if reads and session.get('cart_id'):
        # The pages read the cart the session names: the guest cart is gone now.
        session['cart_id'] = str(customer_cart.pk)


def settle_free_order(order: Order) -> None:
    """Mark an order with nothing to pay as paid (a free download, or a cart a
    gift card covers in full).

    No gateway can take a payment of 0 (Stripe refuses one), so checkout ends
    here instead: the order is confirmed and marked paid inside the caller's
    transaction, and ORDER_PAID fires once that transaction commits, so the
    download links, the receipt and the stock commit see the saved order.
    """
    order.payment_status = 'paid'
    if order.status == 'pending':
        order.confirm()
    order.save(update_fields=['payment_status', 'status'])
    transaction.on_commit(lambda: hook_registry.fire(MorpheusEvents.ORDER_PAID, order=order))


def mark_paid_by_hand(order: Order, *, message: str = 'Marked paid via dashboard') -> bool:
    """Mark an order paid out-of-band (COD, bank transfer, manual) and fire
    ORDER_PAID exactly once. Every fulfillment side-effect — digital download
    tokens, loyalty points, CDP lifetime-value, ad-channel conversion pixels,
    the payment-confirmed email — hangs off ORDER_PAID, so simply flipping
    ``payment_status`` (as this used to) silently delivered nothing. Idempotent:
    a no-op (returns False) when the order is already paid, so a double click
    can't double-fire the event. A card payment held until the order ships is
    never marked paid by hand: the money would stay held, and "Charge now" on
    the Payment panel takes it.
    """
    with transaction.atomic():
        stored = Order.objects.select_for_update().only('payment_status', 'status').get(pk=order.pk)
        # A refunded order was paid once already; a copy loaded before someone else
        # moved the order decides nothing.
        taken = ('paid', 'authorized', 'refunded', 'partially_refunded')
        if stored.payment_status in taken or stored.status != order.status:
            return False
        order.payment_status = 'paid'
        fields = ['payment_status', 'updated_at']
        if order.status == 'pending':
            # Same as the online paths (Stripe, PayPal): a paid order is confirmed.
            # Left pending, it dropped out of every paid-order count.
            order.confirm()
            fields.append('status')
        order.save(update_fields=fields)
        order.log_event('PAYMENT_MARKED_PAID', message=message)
    hook_registry.fire(MorpheusEvents.ORDER_PAID, order=order)
    return True
