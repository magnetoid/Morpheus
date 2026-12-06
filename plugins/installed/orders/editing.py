"""Editing the lines of a placed order (A10b, v0.201.0).

A customer who ordered cash on delivery, by bank transfer or from a payment
link rings up before anything is sent: one more of this, none of that. Until
now the only way was to cancel the order and place another.

One function, ``edit_order``, serves the order page's form and Linda's
``orders.edit_lines``. What it may change, and how the order is priced after:

- **Which orders.** Nobody has paid it (``unpaid``, or a card hold that was
  given back), nothing has been sent, and it is pending, confirmed or
  processing. A paid order keeps its lines: its money would have to move too,
  and the payment apps know one amount per order (refund it or cancel it
  instead). An order partly paid with a gift card, points or store credit, one
  split between vendors and one whose card payment was started for the placed
  amount also stay as they are; their owners say so through
  ``ORDER_EDIT_BLOCKERS``.
- **Which lines.** Goods that go in a parcel. A download or a service was
  delivered, or is delivered by its own app, the moment the order was placed,
  and a promotion's gift line belongs to the promotion.
- **The price.** What the customer agreed stays agreed: a line keeps its unit
  price, also for more units of it, and the order keeps its discount in
  proportion to the goods that stay (the rule a return is valued by,
  ``ReturnService._compute_refund``). A product added now costs what it costs
  now, without the order's discount. Shipping stays as placed unless the
  merchant types another amount. Tax is what checkout would charge the new
  lines today (``ORDER_TAX_QUOTE``, answered by the tax app). Whatever the
  placed total held on top of those four (a named extra such as a pledge) stays.
- **Stock.** The order's holds are given back and made again for the new lines
  (``ORDER_REBUILD_STOCK``, fired so that a short rolls the whole edit back).
- **After.** One timeline entry, ``ORDER_EDITED`` after commit (the "your order
  was updated" email, when asked), and an order paid by link is held open for
  its payment window again.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from django.db import transaction
from djmoney.money import Money

logger = logging.getLogger('morpheus.orders')

EDITABLE_STATUSES = ('pending', 'confirmed', 'processing')
#: Nobody has paid: never charged, or a held card given back.
UNPAID = ('unpaid', 'released')
#: More units of one line than any order holds; a typing slip stops here.
MAX_UNITS = 10_000
#: The largest amount an order's money columns hold (14 digits, 2 of them cents).
MAX_AMOUNT = Decimal('999999999999.99')
_CENT = Decimal('0.01')
#: Kinds their own app delivers, whatever the "ships" switch says: a download
#: left as "ships" is still handed over the moment an offline order is placed.
_DELIVERED_PRODUCTS = ('digital', 'service')
_DELIVERED_VARIANTS = ('digital', 'audiobook', 'virtual')
#: The order's amounts, all of which an edit writes.
_AMOUNTS = ('subtotal', 'shipping_total', 'tax_total', 'discount_total', 'total')
#: The order fields an edit writes; put back on the caller's copy when it fails.
_WRITTEN = (*_AMOUNTS, 'metadata')
#: Order metadata an edit keeps. How many edits the lines have had: a copy
#: loaded before the last one is refused, whatever its total says.
EDITS_KEY = 'line_edits'
#: ...and how many units of each line the order's discount is spread over.
#: Units an edit adds are never discounted, and the next edit must still know
#: which those were, or taking them off again would take discount off the rest.
DISCOUNTED_KEY = 'discounted_units'


class EditError(Exception):
    """An edit that cannot be made. The message is fit for the merchant."""


@dataclass
class Edited:
    """What ``edit_order`` did."""

    order: Any
    previous_total: Money
    changes: list[dict] = field(default_factory=list)
    notified: bool = False


def notify_default() -> bool:
    """The orders setting ``order_edit_email``: whether the customer is emailed
    about an edit unless the person editing says otherwise."""
    try:
        from plugins.registry import app_registry  # noqa: PLC0415

        return bool(app_registry.get('orders').get_config_value('order_edit_email', True))
    except Exception:  # noqa: BLE001 — a config problem keeps the default
        return True


def _own_reason(order) -> str:
    """The reasons the order itself gives; apps add theirs through the filter."""
    checks = (
        (
            order.status not in EDITABLE_STATUSES,
            f'An order that is {order.get_status_display().lower()} cannot be edited.',
        ),
        (
            order.payment_status not in UNPAID,
            'This order is paid, or its card is held, so its lines stay as they are. '
            'Refund what is not wanted, or cancel it and place it again.',
        ),
        (
            (order.source or '') == 'exchange',
            'An exchange order is made from its return and cannot be edited.',
        ),
        (
            bool((order.metadata or {}).get('store_credit_used')),
            'Part of this order was paid with store credit, so its lines stay as they are.',
        ),
    )
    for refused, reason in checks:
        if refused:
            return reason
    if order.fulfillments.exists():
        return 'A parcel of this order has been recorded, so its lines stay as they are.'
    if order.refunds.exists():
        return 'A refund is recorded on this order, so its lines stay as they are.'
    return ''


def editable_reason(order) -> str:
    """Why this order's lines cannot be edited, in words for the merchant; ''
    when they can."""
    reason = _own_reason(order)
    if reason:
        return reason
    from core.hooks import MorpheusEvents, hook_registry  # noqa: PLC0415

    try:
        reasons = hook_registry.filter(
            MorpheusEvents.ORDER_EDIT_BLOCKERS, [], order=order, raise_errors=True
        )
    except Exception:  # noqa: BLE001 — an owner that cannot answer is a no, not a yes
        logger.warning('orders: ORDER_EDIT_BLOCKERS failed', exc_info=True)
        return 'This order could not be checked for editing just now. Try again in a moment.'
    named = [str(r) for r in reasons if r] if isinstance(reasons, list) else []
    return named[0] if named else ''


def _edit_count(metadata) -> int:
    try:
        return int((metadata or {}).get(EDITS_KEY) or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def _discounted_units(item, recorded) -> int:
    """How many units of a line the order's discount is spread over: all of
    them until the order is edited, then what the last edit recorded."""
    if not isinstance(recorded, dict):
        return item.quantity
    try:
        units = int(recorded.get(str(item.pk), item.quantity))
    except (TypeError, ValueError):
        return item.quantity
    return max(0, min(units, item.quantity))


def _gift_product_ids(order) -> set[str]:
    gifts = (order.metadata or {}).get('gift_lines') or []
    return {str(g.get('product_id')) for g in gifts if isinstance(g, dict) and g.get('product_id')}


def _is_goods(product, variant) -> bool:
    """Goods by their kind, not only by the "ships" switch."""
    if getattr(product, 'product_type', 'simple') in _DELIVERED_PRODUCTS:
        return False
    return getattr(variant, 'variant_type', 'physical') not in _DELIVERED_VARIANTS


def changeable(item, gift_products: set[str] | None = None) -> bool:
    """Whether an order line is one an edit may change: goods that ship, and not
    a promotion's gift."""
    from plugins.installed.orders.services import line_ships  # noqa: PLC0415

    gifts = gift_products if gift_products is not None else _gift_product_ids(item.order)
    is_gift = str(item.product_id) in gifts and not item.unit_price.amount
    return line_ships(item) and _is_goods(item.product, item.variant) and not is_gift


def editable_lines(order) -> list:
    """The lines an edit may change, as the form and Linda's tool list them."""
    gifts = _gift_product_ids(order)
    lines = order.items.select_related('product', 'variant').all()
    return [item for item in lines if changeable(item, gifts)]


def _named_by(sku: str) -> tuple[list, list]:
    """``(variants, products)`` the SKU names: as typed, and only when nothing
    is written that way, whatever its case. Two of each at most: more than one
    is already one too many."""
    from plugins.installed.catalog.models import Product, ProductVariant  # noqa: PLC0415

    for lookup in ('sku', 'sku__iexact'):
        variants = list(
            ProductVariant.objects.select_related('product').filter(
                is_active=True, **{lookup: sku}
            )[:2]
        )
        products = list(Product.objects.filter(**{lookup: sku})[:2])
        if variants or products:
            return variants, products
    return [], []


def find_sellable(sku: str):
    """``(product, variant)`` for the SKU of something that can be added to an
    order: on sale in the shop, and goods that ship. ``variant`` is None for a
    product sold in one form, as checkout files it. Raises ``EditError``
    otherwise, also when the SKU could mean two things."""
    from plugins.installed.catalog.models import Product  # noqa: PLC0415
    from plugins.installed.catalog.variants import has_only_default_variant  # noqa: PLC0415

    sku = (sku or '').strip()
    if not sku:
        raise EditError('Type the SKU of the item to add.')
    variants, products = _named_by(sku)
    # A product sold in one form shares its SKU with the row that counts its
    # stock, so a variant and its own product are one answer, not two.
    owners = {v.product_id for v in variants} | {p.pk for p in products}
    if len(variants) > 1 or len(owners) > 1:
        raise EditError(
            f'More than one item answers to the SKU {sku}. Type it exactly as its product '
            'page shows it, capitals included.'
        )
    variant = variants[0] if variants else None
    product = variant.product if variant is not None else (products[0] if products else None)
    if product is None or not Product.objects.shoppable().filter(pk=product.pk).exists():
        raise EditError(f'Nothing on sale has the SKU {sku}.')
    from plugins.installed.orders.services import _is_prelaunch_preview  # noqa: PLC0415

    if _is_prelaunch_preview(product):
        # The cart's rule: shown before the launch, sold after it.
        raise EditError(f'{product.name} is not on sale yet.')
    active = [v for v in product.variants.all() if v.is_active]
    if variant is not None and has_only_default_variant(product, active):
        # The row that only counts stock: checkout's line names no variant.
        variant = None
    elif variant is None and product.product_type == 'variable' and not active:
        raise EditError(f'Nothing on sale has the SKU {sku}.')
    elif variant is None and product.product_type == 'variable' and len(active) == 1:
        variant = active[0]
    elif variant is None and (len(active) > 1 or product.product_type == 'variable'):
        raise EditError(
            f'{product.name} comes in several versions; use the SKU of the one you mean.'
        )
    target = variant if variant is not None else product
    ships = getattr(target, 'requires_shipping', True) and product.requires_shipping
    if not ships or not _is_goods(product, variant):
        raise EditError(
            f'{product.name} is not sent in a parcel, so it cannot be added to an order here.'
        )
    return product, variant


def _units(raw, label: str) -> int:
    try:
        if isinstance(raw, bool):
            raise ValueError(raw)
        units = int(raw)
        # 2.7 is not 2: int() cuts it, and the order would then say 2.
        if isinstance(raw, (float, Decimal)) and units != raw:
            raise ValueError(raw)
    except (TypeError, ValueError, OverflowError):
        raise EditError(f'{label}: the quantity must be a whole number.') from None
    if units < 0 or units > MAX_UNITS:
        raise EditError(f'{label}: the quantity must be between 0 and {MAX_UNITS}.')
    return units


def _named_tax(lines) -> list[dict]:
    """Tax lines as the order keeps them for its invoice: a label and an amount."""
    out = []
    for line in lines or []:
        try:
            amount = Decimal(str(line['amount'])).quantize(_CENT)
        except (KeyError, TypeError, ArithmeticError):
            continue
        if line.get('label') and amount:
            out.append({'label': str(line['label']), 'amount': str(amount)})
    return out


def _tax(order, lines, discount: Decimal, shipping: Decimal, currency: str):
    """``(tax, tax_lines, tax_included)`` for the new lines, from the tax app."""
    from core.hooks import MorpheusEvents, hook_registry  # noqa: PLC0415

    quote = hook_registry.filter(
        MorpheusEvents.ORDER_TAX_QUOTE,
        None,
        lines=lines,
        address=order.shipping_address or order.billing_address or {},
        discount=Money(discount, currency),
        shipping=Money(shipping, currency),
        raise_errors=True,
    )
    if not isinstance(quote, dict):
        return Decimal('0'), [], []
    tax = quote.get('tax')
    amount = Decimal(str(getattr(tax, 'amount', tax) or 0)).quantize(_CENT)
    return amount, _named_tax(quote.get('tax_lines')), _named_tax(quote.get('tax_included'))


def _money(amount: Decimal, currency: str) -> str:
    return f'{amount:.2f} {currency}'


def _fits(amount: Decimal) -> Decimal:
    """The amount, or a refusal when the order's columns cannot hold it (the
    database would refuse it with an error nobody can read)."""
    if amount > MAX_AMOUNT:
        raise EditError('That makes the order larger than an order can be.')
    return amount


def edit_order(  # noqa: PLR0912, PLR0913, PLR0915 — one transaction, read top to bottom
    order,
    *,
    quantities: dict | None = None,
    add: list[dict] | None = None,
    shipping=None,
    note: str = '',
    actor=None,
    notify: bool | None = None,
) -> Edited:
    """Change the lines of an order nobody has paid and nothing was sent from.

    ``quantities`` maps order line ids to their new units (0 takes the line
    off); ``add`` lists ``{'sku', 'quantity'}`` of goods to add; ``shipping`` is
    a new shipping amount, or None to keep the one placed. Raises ``EditError``
    with a message for the merchant, and then nothing was changed.
    """
    from core.hooks import MorpheusEvents, hook_registry  # noqa: PLC0415
    from core.sale_countries import CountryNeeded, NotSoldInCountry, check_line  # noqa: PLC0415
    from plugins.installed.orders.models import Order, OrderItem  # noqa: PLC0415
    from plugins.installed.orders.payment_deadline import hold_for_payment  # noqa: PLC0415
    from plugins.installed.orders.services import (  # noqa: PLC0415
        _resolve_unit_price,
        address_country,
    )
    from plugins.installed.orders.tasks import OFFLINE_GATEWAYS  # noqa: PLC0415

    notify = notify_default() if notify is None else bool(notify)
    note = (note or '').strip()[:500]
    # The edit works on the caller's own order. When it fails, the database
    # keeps the order as it was, and so must this copy: the form shows it again.
    as_loaded = {name: getattr(order, name) for name in _WRITTEN}
    try:
        with transaction.atomic():
            # Lock the row and work on the caller's own instance (its status is
            # a protected field, so it cannot be read again into it); one that
            # is out of date is refused.
            row = (
                Order.objects.select_for_update()
                .filter(pk=order.pk)
                .values('status', 'payment_status', 'metadata', *_AMOUNTS)
                .first()
            )
            stored = row['metadata'] if row and isinstance(row['metadata'], dict) else {}
            # Every amount, not the total alone: another edit can move goods
            # into shipping and leave the total where it was, and this one
            # would then price the new lines with the old parts.
            if (
                row is None
                or row['status'] != order.status
                or row['payment_status'] != order.payment_status
                or _edit_count(stored) != _edit_count(order.metadata)
                or any(
                    abs(Decimal(str(row[name])) - getattr(order, name).amount) >= _CENT
                    for name in _AMOUNTS
                )
            ):
                raise EditError('This order changed meanwhile; reload it and try again.')
            # Other apps write their own keys to the metadata; keep theirs.
            order.metadata = stored
            reason = editable_reason(order)
            if reason:
                raise EditError(reason)

            currency = str(order.total.currency)
            gifts = _gift_product_ids(order)
            items = list(order.items.select_related('product', 'variant').all())
            by_id = {str(item.pk): item for item in items}
            wanted: dict[str, int] = {}
            for raw_id, raw_units in (quantities or {}).items():
                item = by_id.get(str(raw_id))
                if item is None:
                    raise EditError('One of the lines is no longer on this order; reload it.')
                units = _units(raw_units, item.product_name)
                if units != item.quantity and not changeable(item, gifts):
                    raise EditError(
                        f'{item.product_name} is not sent in a parcel, or is a gift, '
                        'and cannot be changed here.'
                    )
                wanted[str(item.pk)] = units

            # Something added that the order already holds is more of that line,
            # at that line's price.
            fresh: list[tuple] = []
            for entry in add or []:
                units = _units((entry or {}).get('quantity'), 'The item to add')
                if not units:
                    continue
                product, variant = find_sellable((entry or {}).get('sku', ''))
                try:
                    # Added goods ship; the order's address says where.
                    check_line(
                        product=product,
                        ships=True,
                        address_country=address_country(
                            order.shipping_address or order.billing_address
                        ),
                        require_country=True,
                    )
                except (NotSoldInCountry, CountryNeeded) as refused:
                    raise EditError(str(refused)) from refused
                match = next(
                    (
                        item
                        for item in items
                        if item.product_id == product.pk
                        and item.variant_id == (variant.pk if variant is not None else None)
                        and changeable(item, gifts)
                    ),
                    None,
                )
                if match is not None:
                    key = str(match.pk)
                    wanted[key] = wanted.get(key, match.quantity) + units
                    if wanted[key] > MAX_UNITS:
                        raise EditError(f'{match.product_name}: too many units.')
                    continue
                target = variant if variant is not None else product
                price = _resolve_unit_price(
                    target, currency, fallback=product, customer=order.customer
                )
                # Checkout's rule: 0 is "not priced yet" unless given away on purpose.
                if price.amount < 0 or (not price.amount and not getattr(target, 'is_free', False)):
                    raise EditError(f'{product.name} has no price yet, so it cannot be added.')
                if str(price.currency) != currency:
                    raise EditError(
                        f'{product.name} is priced in {price.currency}; this order is in {currency}.'
                    )
                fresh.append((product, variant, units, price))

            # The discount belongs to the units it was given on. Their value
            # before and after sets how much of it stays.
            recorded = stored.get(DISCOUNTED_KEY)
            placed_value = sum(
                (item.unit_price.amount * _discounted_units(item, recorded) for item in items),
                Decimal('0'),
            )
            kept_value = Decimal('0')
            discounted: dict[str, int] = {}
            changes: list[dict] = []
            for item in items:
                units = wanted.get(str(item.pk), item.quantity)
                keeps = min(units, _discounted_units(item, recorded))
                kept_value += item.unit_price.amount * keeps
                if units:
                    discounted[str(item.pk)] = keeps
                if units == item.quantity:
                    continue
                changes.append(
                    {
                        'sku': item.sku,
                        'name': item.product_name,
                        'before': item.quantity,
                        'after': units,
                    }
                )
                if units == 0:
                    item.delete()
                    continue
                _fits(item.unit_price.amount * units)
                item.quantity = units
                item.total_price = item.unit_price * units
                item.save(update_fields=['quantity', 'total_price'])
            for product, variant, units, price in fresh:
                _fits(price.amount * units)
                added = OrderItem.objects.create(
                    order=order,
                    product=product,
                    variant=variant,
                    product_name=product.name,
                    variant_name=variant.name if variant is not None else '',
                    sku=variant.sku if variant is not None else product.sku,
                    quantity=units,
                    unit_price=price,
                    total_price=price * units,
                )
                discounted[str(added.pk)] = 0
                changes.append(
                    {
                        'sku': variant.sku if variant is not None else product.sku,
                        'name': product.name,
                        'before': 0,
                        'after': units,
                    }
                )

            placed_shipping = order.shipping_total.amount
            if shipping is None or str(shipping).strip() == '':
                new_shipping = placed_shipping
            else:
                try:
                    new_shipping = Decimal(str(shipping)).quantize(_CENT, rounding=ROUND_HALF_UP)
                except ArithmeticError:
                    raise EditError('The shipping amount must be a number.') from None
                if new_shipping < 0:
                    raise EditError('The shipping amount cannot be below zero.')
                _fits(new_shipping)
            if not changes and new_shipping == placed_shipping:
                raise EditError('Nothing was changed.')

            lines = list(order.items.select_related('product', 'variant').all())
            if not any(changeable(line, gifts) or line.unit_price.amount for line in lines):
                raise EditError('An order needs at least one item. Cancel it instead.')

            subtotal = sum((line.unit_price.amount * line.quantity for line in lines), Decimal('0'))
            placed_discount = order.discount_total.amount
            discount = Decimal('0')
            if placed_value > 0:
                discount = (placed_discount * kept_value / placed_value).quantize(
                    _CENT, rounding=ROUND_HALF_UP
                )
            discount = min(discount, subtotal)
            # What the placed total held on top of its four parts stays on it.
            placed_parts = (
                order.subtotal.amount + placed_shipping + order.tax_total.amount - placed_discount
            )
            extras = Decimal('0')
            if placed_parts >= 0:
                extras = max(order.total.amount - placed_parts, Decimal('0'))
            tax, tax_lines, tax_included = _tax(order, lines, discount, new_shipping, currency)
            total = max(subtotal + new_shipping + tax - discount + extras, Decimal('0'))
            for amount in (subtotal, tax, total):
                _fits(amount)

            previous_total = Money(order.total.amount, currency)
            metadata = dict(order.metadata)
            metadata[EDITS_KEY] = _edit_count(stored) + 1
            for key, value in (
                ('tax_lines', tax_lines),
                ('tax_included', tax_included),
                (DISCOUNTED_KEY, discounted if discount else None),
            ):
                if value:
                    metadata[key] = value
                else:
                    metadata.pop(key, None)
            order.metadata = metadata
            order.subtotal = Money(subtotal, currency)
            order.shipping_total = Money(new_shipping, currency)
            order.tax_total = Money(tax, currency)
            order.discount_total = Money(discount, currency)
            order.total = Money(total.quantize(_CENT), currency)
            order.save(
                update_fields=[
                    'subtotal',
                    'shipping_total',
                    'tax_total',
                    'discount_total',
                    'total',
                    'metadata',
                    'updated_at',
                ]
            )

            # Fail closed, like the reservation at checkout: a short undoes the
            # edit, and so does a hold that could not be given back or made.
            try:
                hook_registry.filter(
                    MorpheusEvents.ORDER_REBUILD_STOCK, 0, order=order, raise_errors=True
                )
            except Exception as e:
                if type(e).__name__ == 'InsufficientStockError':
                    raise EditError('There is not enough stock for this change.') from e
                logger.error(
                    'orders: stock of %s could not be rebuilt', order.order_number, exc_info=True
                )
                raise EditError(
                    'The stock for this order could not be updated just now, so nothing '
                    'was changed. Try again in a moment.'
                ) from e
            if (order.payment_gateway or '') not in OFFLINE_GATEWAYS:
                # Paid from a link: the customer gets the payment window again.
                hold_for_payment(order, reason='edit')

            said = (
                '; '.join(f'{c["name"]}: {c["before"]} → {c["after"]}' for c in changes)
                or 'shipping changed'
            )
            who = getattr(actor, 'email', '') or getattr(actor, 'username', '') or ''
            message = (
                f'{said}. Total {_money(previous_total.amount, currency)} → '
                f'{_money(order.total.amount, currency)}.'
            )
            if note:
                message += f' {note}'
            if who:
                message += f' ({who})'
            order.log_event('ORDER_EDITED', message[:2000])

            transaction.on_commit(
                lambda: hook_registry.fire(
                    MorpheusEvents.ORDER_EDITED,
                    order=order,
                    changes=changes,
                    previous_total=previous_total,
                    notify=notify,
                    note=note,
                    actor=actor,
                )
            )
    except BaseException:
        for name, value in as_loaded.items():
            setattr(order, name, value)
        raise
    return Edited(order=order, previous_total=previous_total, changes=changes, notified=notify)
