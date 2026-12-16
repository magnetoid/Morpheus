"""Variants made from options: Size (S, M) × Colour (Red, Blue) is four variants.

An option is a catalog ``Attribute`` marked for variants, and its values are
``AttributeValue`` rows, so the shop's filter and the product markup read them with
nothing more to set up. The options page, Linda's ``products.create_variants`` and
the CSV import all come through here.

Nothing is ever deleted: a combination the product has is kept as it is, and only
the missing ones are made.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import product as combinations

from django.db import transaction
from django.utils.text import slugify
from djmoney.money import Money

from morpheus.core import MorpheusEvents, hook_registry

MAX_OPTIONS = 3
MAX_VARIANTS = 100
#: Where a value stands in its variant's name.
JOIN = ' / '


class OptionError(Exception):
    """Why variants cannot be made, in words for the merchant."""


@dataclass
class Result:
    created: list = field(default_factory=list)
    kept: int = 0
    retired: object | None = None  # the hidden default variant, now switched off
    stock_set: int = 0

    def __str__(self) -> str:
        made = len(self.created)
        text = f'{made} variant{"" if made == 1 else "s"} created'
        if self.kept:
            text += f', {self.kept} already there'
        return f'{text}.'


def _key(text: str) -> str:
    return ' '.join((text or '').split()).casefold()


def _slug(model, text: str, **scope) -> str:
    """An address for ``text`` that no other row in ``scope`` has."""
    base = slugify(text)[:40] or hashlib.sha256(_key(text).encode()).hexdigest()[:10]
    slug, n = base, 2
    while model.objects.filter(slug=slug, **scope).exists():
        slug, n = f'{base}-{n}', n + 1
    return slug


def _named(queryset, text: str):
    """The row called ``text``. Compared here: sqlite folds only ASCII letters."""
    wanted = _key(text)
    return next((row for row in queryset if _key(row.name) == wanted), None)


def option_value(option: str, value: str):
    """The ``AttributeValue`` for one option's value, made when the store has none."""
    from plugins.installed.catalog.models import Attribute, AttributeValue

    option, value = ' '.join(option.split()), ' '.join(value.split())
    attribute = _named(Attribute.objects.all(), option)
    if attribute is None:
        attribute = Attribute.objects.create(
            name=option, slug=_slug(Attribute, option), is_variant=True
        )
    elif not attribute.is_variant:
        attribute.is_variant = True
        attribute.save(update_fields=['is_variant'])
    values = list(attribute.values.all())
    found = _named(values, value)
    if found is None:
        found = AttributeValue.objects.create(
            attribute=attribute,
            name=value,
            slug=_slug(AttributeValue, value, attribute=attribute),
            # In the order they were entered: S, M, L, not L, M, S.
            sort_order=max((v.sort_order for v in values), default=-1) + 1,
        )
    return found


def options_of(variant) -> dict[str, str]:
    """What a variant is, option by option, in the order its name says it:
    ``{'Size': 'M', 'Colour': 'Red'}``. A typed size stands in for a Size option."""
    out = {
        v.attribute.name: v.name for v in variant.attribute_values.all() if v.attribute.is_variant
    }
    size = (variant.size or '').strip()
    if size and 'size' not in {_key(name) for name in out}:
        out['Size'] = size
    parts = [_key(part) for part in (variant.name or '').split(JOIN.strip())]

    def place(item):
        return parts.index(_key(item[1])) if _key(item[1]) in parts else len(parts)

    return dict(sorted(out.items(), key=place))


def combination(options: dict[str, str]) -> frozenset:
    """Options as something two variants can be compared by."""
    return frozenset((_key(name), _key(value)) for name, value in options.items())


def product_options(product) -> list[tuple[str, list[str]]]:
    """The options a product's variants use, with their values, to show in a form."""
    found: dict[str, tuple[str, dict[str, str]]] = {}
    variants = product.variants.prefetch_related('attribute_values__attribute')
    for variant in variants.order_by('sort_order', 'created_at'):
        for name, value in options_of(variant).items():
            found.setdefault(_key(name), (name, {}))[1].setdefault(_key(value), value)
    return [(name, list(values.values())) for name, values in found.values()]


def default_price(product):
    """What a new variant costs when nobody says: the product's price, else the
    lowest price among its variants. Always written on the variant, because saving a
    variable product in the editor sets the product's own price to 0."""
    from plugins.installed.catalog.models import cheapest_variant_price

    if product.price is not None and product.price.amount:
        return product.price
    cheapest = cheapest_variant_price([v for v in product.variants.all() if v.is_active])
    if cheapest is not None and cheapest.amount:
        return cheapest
    # A download given away stays free; a thing that ships waits for a price.
    return None if product.requires_shipping else product.price


def free_variant_sku(product, values=()) -> str:
    """``SHIRT-S-RED``, numbered when another variant has it."""
    from plugins.installed.catalog.models import ProductVariant

    parts = [re.sub(r'[^A-Z0-9.]', '', str(v).upper())[:12].strip('.') for v in values]
    base = '-'.join([(product.sku or product.slug.upper())[:60], *(p for p in parts if p)])
    sku, n = base, 2
    while ProductVariant.objects.filter(sku=sku).exists():
        sku, n = f'{base}-{n}', n + 1
    return sku


def new_variant(product, *, name: str, sku: str = '', values=(), **fields):
    """An unsaved variant that ships, is taxed and is delivered as its product is."""
    from plugins.installed.catalog.models import ProductVariant

    ships = bool(product.requires_shipping) and product.product_type != 'digital'
    fields.setdefault('variant_type', 'physical' if ships else 'digital')
    fields.setdefault('requires_shipping', ships)
    last = product.variants.order_by('-sort_order').values_list('sort_order', flat=True).first()
    fields.setdefault('sort_order', 0 if last is None else last + 1)
    return ProductVariant(
        product=product,
        name=name[:200],
        sku=sku or free_variant_sku(product, values or [name]),
        is_taxable=product.is_taxable,
        **fields,
    )


def set_options(variant, options: dict[str, str]) -> None:
    """Make ``options`` the saved variant's options, all of them."""
    old = [v for v in variant.attribute_values.all() if v.attribute.is_variant]
    variant.attribute_values.remove(*old)
    variant.attribute_values.add(*(option_value(n, v) for n, v in options.items()))
    if variant.size and 'size' in {_key(name) for name in options}:
        variant.size = ''  # said by the option now
        variant.save(update_fields=['size', 'updated_at'])


def has_variants_now(product, *, keep_type: bool = False):
    """The product gained real variants: it is a variable one (unless ``keep_type``),
    and the hidden default variant that counted its stock is switched off (returned),
    or the page would offer "Default" beside them."""
    from plugins.installed.catalog.variants import is_default_variant

    retired = None
    active = list(product.variants.filter(is_active=True))
    if any(not is_default_variant(v) for v in active):
        for variant in active:
            if is_default_variant(variant):
                variant.is_active = False
                variant.save(update_fields=['is_active', 'updated_at'])
                retired = variant
        if not keep_type and product.product_type in ('simple', 'digital'):
            product.product_type = 'variable'
    product.save()  # also tells search and the feeds about the variants
    return retired


def _clean(options) -> list[tuple[str, list[str]]]:
    cleaned, seen = [], set()
    for raw_name, values in options:
        name = ' '.join(str(raw_name or '').split())
        wanted: dict[str, str] = {}
        for value in values:
            wanted.setdefault(_key(str(value)), ' '.join(str(value).split()))
        kept = [v for v in wanted.values() if v]
        if not name and not kept:
            continue
        if not name:
            raise OptionError('Give the option a name, such as Size.')
        if not kept:
            raise OptionError(f'Give {name} at least one value.')
        if len(name) > 100 or any(len(v) > 100 for v in kept):
            raise OptionError('An option name or value can be at most 100 characters long.')
        if _key(name) in seen:
            raise OptionError(f'{name} is there twice. Put all its values on one line.')
        seen.add(_key(name))
        cleaned.append((name, kept))
    if not cleaned:
        raise OptionError('Enter at least one option with its values, such as Size: S, M, L.')
    if len(cleaned) > MAX_OPTIONS:
        raise OptionError(f'A product can have up to {MAX_OPTIONS} options.')
    count = 1
    for _name, values in cleaned:
        count *= len(values)
    if count > MAX_VARIANTS:
        raise OptionError(
            f'That makes {count} variants; {MAX_VARIANTS} at a time is the most. '
            'Take some values out.'
        )
    return cleaned


def _give_new_options(product, options) -> set[frozenset]:
    """The combinations the product has, after each variant that lacks one of
    ``options`` was given its first value (a shirt sold by size, now in colours too)."""
    existing = [
        (variant, options_of(variant))
        for variant in product.variants.prefetch_related('attribute_values__attribute')
    ]
    existing = [(variant, mine) for variant, mine in existing if mine]
    asked = {_key(name) for name, _values in options}
    for _variant, mine in existing:
        for name in mine:
            if _key(name) not in asked:
                raise OptionError(
                    f'The variants already use {name}. Keep it in the list, with its values.'
                )
    taken = {combination(mine) for _variant, mine in existing}
    for variant, mine in existing:
        by_key = {_key(name): value for name, value in mine.items()}
        full = {name: by_key.get(_key(name), values[0]) for name, values in options}
        if len(full) == len(mine) or combination(full) in taken:
            continue
        variant.attribute_values.add(
            *(option_value(name, full[name]) for name in full if _key(name) not in by_key)
        )
        if variant.name == JOIN.join(mine.values()):
            variant.name = JOIN.join(full.values())[:200]
            variant.save(update_fields=['name', 'updated_at'])
        taken.add(combination(full))
    return taken


def create_variants(product, options, *, price=None, stock: int | None = None) -> Result:
    """Make every combination of ``options`` the product does not have yet.

    ``options``: ``[('Size', ['S', 'M']), ('Colour', ['Red'])]``. ``price`` (a number,
    in the product's currency) and ``stock`` (units of each, in the default warehouse)
    are for the new variants only. All or nothing; raises ``OptionError``.
    """
    from plugins.installed.catalog.models import Product

    options = _clean(options)
    if price is not None:
        price = Decimal(str(price))
        if not price.is_finite() or not 0 <= price < Decimal('1e12'):
            raise OptionError('The price must be 0 or more.')
    if stock is not None and stock < 0:
        raise OptionError('Stock must be 0 or more.')
    result = Result()
    with transaction.atomic():
        # A second click waits here, and then finds the combinations made.
        Product.objects.select_for_update().get(pk=product.pk)
        if product.product_type == 'service':
            raise OptionError('A booking has no variants: its choices live in the booking app.')
        amount = default_price(product)
        if price is not None:
            amount = Money(price, product.price.currency)
        taken = _give_new_options(product, options)
        names = [name for name, _values in options]
        # Looked up once: a hundred variants share a handful of values.
        rows = {(name, v): option_value(name, v) for name, values in options for v in values}
        for values in combinations(*(values for _name, values in options)):
            mine = dict(zip(names, values, strict=True))
            if combination(mine) in taken:
                result.kept += 1
                continue
            variant = new_variant(product, name=JOIN.join(values), values=values, price=amount)
            variant.save()
            variant.attribute_values.set([rows[pair] for pair in mine.items()])
            result.created.append(variant)
        result.retired = has_variants_now(product)
    if stock is not None:
        result.stock_set = sum(
            bool(
                hook_registry.filter(
                    MorpheusEvents.INVENTORY_SET_STOCK,
                    False,
                    product=product,
                    variant=variant,
                    quantity=stock,
                    warehouse_code='',
                    reason='Variants from options',
                )
            )
            for variant in result.created
            if variant.requires_shipping
        )
    return result
