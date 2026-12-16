"""One change to many products: prices by a percentage, tags and categories.

Every product is saved, never updated in bulk: the price history, the search index,
feeds and caches all hear of a product from its save. All of it or none of it.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from babel.numbers import get_currency_precision
from django.db import DatabaseError, transaction
from djmoney.money import Money

from core.pricing import quantize
from morpheus.core import MorpheusEvents, hook_registry

ROUNDINGS = (
    ('exact', 'To the cent'),
    ('whole', 'To a whole number'),
    ('ninety_nine', 'End in .99'),
)
MIN_PERCENT, MAX_PERCENT = Decimal('-95'), Decimal('1000')


class BulkEditError(Exception):
    """Why the change was refused, in words for the merchant. Nothing was changed."""


class PricesChanged(BulkEditError):
    """The prices are no longer the ones the merchant saw when they chose the percentage."""


def price_stamp(products) -> str:
    """The prices ``products`` have now, as one short text. A percentage applied twice
    (a double click, two people at once) is caught by comparing it, with no mark to lose:
    saving a product drops cached entries, so a mark kept in the cache is gone at once."""
    from plugins.installed.catalog.models import ProductVariant

    ids = [pk for (pk,) in products.order_by('pk').values_list('pk')]
    rows = [
        *products.order_by('pk').values_list('pk', 'price', 'price_currency'),
        *ProductVariant.objects.filter(product__in=ids)
        .order_by('pk')
        .values_list('pk', 'price', 'price_currency'),
    ]
    return hashlib.sha256(repr([tuple(map(str, row)) for row in rows]).encode()).hexdigest()[:32]


@dataclass
class BulkResult:
    products: int = 0
    prices: int = 0

    def __str__(self) -> str:
        text = f'Changed {self.products} product{"" if self.products == 1 else "s"}'
        if self.prices:
            text += f' ({self.prices} price{"" if self.prices == 1 else "s"})'
        return f'{text}.'


def new_price(price: Money, percent: Decimal, rounding: str = 'exact') -> Money:
    """``price`` moved by ``percent``. A price above zero stays above zero: 0 is free.

    Rounding never turns a cut into a rise, or a rise into a cut: the price then stays.
    """
    moved = _rounded(price.amount * (100 + percent) / 100, str(price.currency), rounding)
    if (moved.amount - price.amount) * percent < 0:
        return price
    return moved


def _rounded(amount: Decimal, currency: str, rounding: str) -> Money:
    cents = get_currency_precision(currency)
    if rounding == 'whole' or (rounding == 'ninety_nine' and cents == 0):
        return Money(max(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP), Decimal(1)), currency)
    if rounding == 'ninety_nine':
        # The nearest one: 9.00 is 8.99.
        nearest = amount.quantize(Decimal(1), rounding=ROUND_HALF_UP) - Decimal('0.01')
        return Money(max(nearest, Decimal('0.99')), currency)
    return Money(max(quantize(amount, currency), Decimal(1).scaleb(-cents)), currency)


def _move(row, percent, rounding, cap=None) -> bool:
    """Give one product or variant its new price; False when it has none of its own."""
    if row.price is None or row.price.amount <= 0:
        return False
    price = new_price(row.price, percent, rounding)
    if price == row.price:
        return False
    half_a_cent = Decimal('0.5').scaleb(-get_currency_precision(str(price.currency)))
    if cap and abs(price.amount - row.price.amount) > row.price.amount * cap / 100 + half_a_cent:
        raise BulkEditError(
            f'Rounded, the price of "{row}" would go from {row.price.amount} to {price.amount}, '
            f'more than the {cap:g}% allowed at once. Nothing was changed.'
        )
    if price.amount >= Decimal(10) ** 12:  # the column holds 14 digits, 2 of them cents
        raise BulkEditError(f'The new price of "{row}" would be too large to store.')
    row.price = price
    return True


def check_percent(percent: Decimal) -> None:
    if not percent.is_finite() or not MIN_PERCENT <= percent <= MAX_PERCENT:
        raise BulkEditError(f'Change prices by {MIN_PERCENT}% to +{MAX_PERCENT}%.')


def bulk_edit(  # noqa: PLR0912, PLR0913
    products,
    *,
    price_percent: Decimal | None = None,
    rounding: str = 'exact',
    add_tags=(),
    remove_tags=(),
    category=None,
    also_in=None,
    seen_prices: str = '',
    max_change_pct: Decimal | None = None,
) -> BulkResult:
    """Apply the same change to each of ``products`` (a Product queryset).

    ``category`` becomes the primary category; ``also_in`` is added beside it. Prices
    fixed for one market, and scheduled price changes, are left as they are.
    ``seen_prices`` is the ``price_stamp`` the percentage was chosen on;
    ``max_change_pct`` limits what each price may move by, rounding included.
    """
    from plugins.installed.catalog.models import Product

    add_tags = [t for t in dict.fromkeys(str(t).strip()[:100] for t in add_tags) if t]
    remove = {t for t in (str(t).strip().lower() for t in remove_tags) if t}
    if price_percent is not None:
        check_percent(price_percent)
    if rounding not in dict(ROUNDINGS):
        raise BulkEditError('Choose how to round the new prices.')
    if not (price_percent or add_tags or remove or category or also_in):
        raise BulkEditError('Choose at least one change.')

    result = BulkResult()
    try:
        with transaction.atomic():
            ids = list(products.values_list('pk', flat=True))
            # Locked, in one order: two edits at once move a price one after the other.
            rows = list(
                Product.objects.select_for_update(of=('self',)).filter(pk__in=ids).order_by('pk')
            )
            now = Product.objects.filter(pk__in=ids)
            if price_percent and seen_prices and seen_prices != price_stamp(now):
                raise PricesChanged(
                    'These prices changed after you opened the form, so nothing more was '
                    'changed. If you clicked Apply twice, your change was made once.'
                )
            for product in rows:
                fields = {'updated_at'}
                if price_percent:
                    if _move(product, price_percent, rounding, max_change_pct):
                        fields.add('price')
                        result.prices += 1
                    for variant in product.variants.select_for_update(of=('self',)):
                        if _move(variant, price_percent, rounding, max_change_pct):
                            variant.save(update_fields=['price', 'updated_at'])
                            result.prices += 1
                if category is not None and product.category_id != category.pk:
                    product.category = category
                    fields.add('category')
                if also_in is not None and product.category_id != also_in.pk:
                    product.additional_categories.add(also_in)
                if remove:
                    gone = [t for t in product.tags.names() if t.lower() in remove]
                    if gone:
                        product.tags.remove(*gone)
                if add_tags:
                    product.tags.add(*add_tags)
                product.save(update_fields=fields)
                result.products += 1
            if rows:
                # Each save cleared the shared caches (the API's, the feeds') before the
                # commit, so a request in between may have filled them with the old prices.
                last = rows[-1]
                transaction.on_commit(
                    lambda: hook_registry.fire(MorpheusEvents.PRODUCT_UPDATED, product=last)
                )
    except DatabaseError as e:
        raise BulkEditError('The change could not be saved, so nothing was changed.') from e
    return result
