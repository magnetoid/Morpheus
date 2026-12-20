"""CSV importer / exporter for the catalog.

Rows with the same ``slug`` (else ``sku``) are one product. Its own columns
(``PRODUCT_FIELDS``) go on any of them, usually the first. A row that fills a
``variant_…`` or ``option…`` column is also one variant, and a row with
``image_url`` one photo::

    slug,name,price,option1_name,option1_value,variant_sku,variant_price,image_url
    shirt,Shirt,20,Size,S,SHIRT-S,,https://…/front.jpg
    shirt,,,,M,SHIRT-M,22,https://…/back.jpg

A blank cell, or a column the file does not have, leaves what the product has.
Nothing is deleted: variants and photos the file does not name stay. A product is
found by SKU, else by slug, and imports whole or not at all.

Two more columns set stock and are never exported: ``stock`` (units on hand, of the
row's variant or of a product sold in one form) and ``warehouse_code`` (else the
default warehouse). The inventory app writes them through INVENTORY_SET_STOCK, so a
store with it off imports the product and leaves stock alone.

Photos are fetched afterwards by ``importers.fetch_images``.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation
from functools import partial
from itertools import zip_longest

from django.db import transaction
from django.utils.text import slugify
from djmoney.money import Money

from plugins.installed.catalog.shipping_details import FIELDS as SHIPPING_FIELDS
from plugins.installed.catalog.shipping_details import SIDES
from plugins.installed.catalog.shipping_details import clean as clean_shipping
from plugins.installed.importers.base import BaseImporter

logger = logging.getLogger('morpheus.importers.csv')


PRODUCT_FIELDS = [
    'sku',
    'name',
    'slug',
    'product_type',
    'price',
    'currency',
    'status',
    'short_description',
    'description',
    'weight',
    *SHIPPING_FIELDS,
    'category_slug',
    'is_featured',
    'compare_at_price',
]
OPTIONS = (1, 2, 3)
OPTION_FIELDS = [f'option{n}_{part}' for n in OPTIONS for part in ('name', 'value')]
VARIANT_FIELDS = [
    'variant_name',
    'variant_sku',
    'variant_price',
    'variant_compare_at_price',
    'variant_barcode',
    'variant_type',
    'variant_weight',
    *(f'variant_{side}' for side in SIDES),
    'variant_active',
    'variant_image_url',
]
IMAGE_FIELDS = ['image_url', 'image_alt']
CSV_FIELDS = [*PRODUCT_FIELDS, *OPTION_FIELDS, *VARIANT_FIELDS, *IMAGE_FIELDS]
STOCK_FIELDS = ['stock', 'warehouse_code']


def read_rows(data: bytes) -> tuple[list[dict], list[str]]:
    """A CSV file as rows, and its column names that mean nothing here.

    Takes what spreadsheets write: a byte-order mark, and semicolons or tabs between
    the cells. ``ValueError`` says why a file cannot be read."""
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError(
            'This file is not saved as UTF-8. In Excel, choose "CSV UTF-8" when saving it.'
        ) from None
    header = text.lstrip().split('\n', 1)[0]
    delimiter = max(',;\t', key=header.count)
    reader = csv.DictReader(io.StringIO(text.lstrip()), delimiter=delimiter)
    names = [(name or '').strip().lower() for name in reader.fieldnames or ()]
    reader.fieldnames = names
    if not {'sku', 'slug', 'name'} & set(names):
        raise ValueError('The first row must name the columns, and one of them sku, slug or name.')
    rows = [{k: v for k, v in row.items() if k} for row in reader]  # no key: cells past the header
    known = {*CSV_FIELDS, *STOCK_FIELDS, ''}
    return rows, [name for name in names if name not in known]


def _text(row: dict, column: str) -> str:
    return str(row.get(column) or '').strip()


def _number(row: dict, column: str) -> Decimal | None:
    text = _text(row, column)
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        value = Decimal('NaN')
    if not value.is_finite() or value < 0:
        raise ValueError(f'{column} {text!r} is not a number such as 9.50')
    return value


def _yes(text: str) -> bool:
    return text.lower() in {'1', 'true', 'yes', 'y'}


class CsvProductImporter(BaseImporter):
    source = 'csv'

    def __init__(self, *, rows: Iterable[dict]) -> None:
        super().__init__()
        self._rows = list(rows)
        self._photos: dict[str, list[dict]] = {}

    def run(self, *, started_by: str = ''):
        summary = super().run(started_by=started_by)
        for product_id, photos in self._photos.items():
            transaction.on_commit(partial(self._fetch, product_id, photos))
        return summary

    def _fetch(self, product_id: str, photos: list[dict]) -> None:
        from plugins.installed.importers.tasks import fetch_images

        try:
            fetch_images.delay(str(self.run_id or ''), product_id, photos)
        except Exception as e:  # noqa: BLE001 — the products are in; say what is not
            logger.error('csv import: photos not queued: %s', e)
            self.summary.errors.append(f'photos could not be queued: {e}')

    def _run(self) -> None:
        for key, rows in self._products():
            # Counted apart, and added only once the product is in.
            counts: dict[str, int] = {}
            try:
                with transaction.atomic():
                    product, stock, photos = self._product(rows, counts)
            except Exception as e:  # noqa: BLE001
                self.summary.increment('product_errored')
                self.summary.errors.append(f'{key}: {e}')
                logger.warning('csv import: %s left out: %s', key, e)
                continue
            self.summary.increment('product_upserted')
            for name, n in counts.items():
                self.summary.increment(name, n)
            for row, variant in stock:
                self._set_stock(row, product, variant)
            if photos:
                self._photos[str(product.pk)] = photos
                self.summary.increment('images_queued', len(photos))

    def _products(self) -> list[tuple[str, list[dict]]]:
        """The rows of each product, in the file's order."""
        groups: dict[str, list[dict]] = {}
        by_sku: dict[str, str] = {}
        for row in self._rows:
            if not any(str(v or '').strip() for v in row.values()):
                continue
            slug, sku = _text(row, 'slug'), _text(row, 'sku')
            key = (
                slug or by_sku.get(sku) or sku or _text(row, 'name') or 'a row with no sku or slug'
            )
            if sku:
                by_sku.setdefault(sku, key)
            groups.setdefault(key, []).append(row)
        return list(groups.items())

    # ── One product ─────────────────────────────────────────────────────────

    def _product(self, rows: list[dict], counts: dict):
        from plugins.installed.catalog.models import Category
        from plugins.installed.catalog.options import has_variants_now

        skus = {_text(row, 'sku') for row in rows} - {''}
        if len(skus) > 1:
            raise ValueError(
                f'its rows have different SKUs ({", ".join(sorted(skus))}); '
                "a variant's own goes in variant_sku"
            )
        # The product's columns may stand on any of its rows.
        row = {
            f: next((t for r in reversed(rows) if (t := _text(r, f))), '') for f in PRODUCT_FIELDS
        }
        product, new = self._find_or_new(row)
        old_currency = str(product.price.currency)
        self._fill(product, row)
        if row['category_slug']:
            product.category, _ = Category.objects.get_or_create(
                slug=row['category_slug'],
                defaults={'name': row['category_slug'].replace('-', ' ').title()},
            )
        if new:
            product.save()  # its variants need it there

        stock, photos, names = [], [], {}
        for line in rows:
            variant = None
            for n in OPTIONS:  # the options' names need only stand on the first row
                names[n] = _text(line, f'option{n}_name') or names.get(n, '')
            if any(_text(line, f) for f in (*OPTION_FIELDS, *VARIANT_FIELDS)):
                variant = self._variant(product, line, names, counts)
            if _text(line, 'stock'):
                stock.append((line, variant))
            photos += self._line_photos(line, variant)
        if counts.get('variant_created'):
            has_variants_now(product, keep_type=bool(row['product_type']))
        else:
            product.save()
        currency = str(product.price.currency)
        if currency != old_currency and any(
            v.price is not None and str(v.price.currency) != currency
            for v in product.variants.all()
        ):
            raise ValueError(
                f'its variants are priced in {old_currency}; give each a variant_price in {currency}'
            )
        self.upsert(source_id=(row['sku'] or row['slug'] or product.slug)[:200], dest_obj=product)
        return product, stock, photos

    def _find_or_new(self, row: dict):
        """The product these rows are about, and whether it is a new (unsaved) one."""
        from plugins.installed.catalog.models import Product

        for column in ('slug', 'category_slug'):
            if row[column] and not re.fullmatch(r'[-a-zA-Z0-9_]+', row[column]):
                raise ValueError(
                    f'{column} {row[column]!r} may hold only letters a-z, digits, - and _'
                )
        product = Product.objects.filter(sku=row['sku']).first() if row['sku'] else None
        holder = Product.objects.filter(slug=row['slug']).first() if row['slug'] else None
        if product is not None and holder not in (None, product):
            raise ValueError(f'another product has the slug {row["slug"]}')
        product = product or holder
        if product is None and not (row['sku'] or row['slug']):
            product = Product.objects.filter(slug=slugify(row['name']) or None).first()
        return (product, False) if product is not None else (self._new(Product, row), True)

    def _new(self, Product, row: dict):
        from plugins.dropshipping.importer import store_currency
        from plugins.installed.catalog.services._helpers import _unique_sku, _unique_slug

        if not row['name']:
            raise ValueError('there is no such product, and a new one needs a name')
        return Product(
            slug=row['slug'] or _unique_slug(row['name'][:280]),
            sku=row['sku'] or _unique_sku(row['name'], fallback_base=row['name']),
            price=Money(0, store_currency()),
        )

    def _fill(self, product, row: dict) -> None:
        """The product's own columns; a blank one is left as it is."""
        from plugins.installed.catalog.models import Product

        for column in ('sku', 'name', 'slug', 'short_description', 'description'):
            if row[column]:
                limit = Product._meta.get_field(column).max_length
                setattr(product, column, row[column][:limit])
        self._fill_prices(product, row)
        if row['status']:
            product.status = self._choice(Product, 'status', row['status'])
        kind = row['product_type'].lower()
        if kind and kind != product.product_type:
            if kind == 'service' or product.product_type == 'service':
                raise ValueError('a booking is made in the booking app, not by a file')
            product.product_type = self._choice(Product, 'product_type', kind)
            if kind == 'digital':
                product.requires_shipping = product.track_inventory = False
        if row['is_featured']:
            product.is_featured = _yes(row['is_featured'])
        if (weight := _number(row, 'weight')) is not None:
            product.weight = weight
        for column in SHIPPING_FIELDS:
            if row[column]:
                setattr(product, column, clean_shipping(column, row[column]))

    @staticmethod
    def _fill_prices(product, row: dict) -> None:
        from moneyed import CurrencyDoesNotExist, get_currency

        currency = str(product.price.currency)
        if row['currency']:
            try:
                currency = get_currency(row['currency'].upper()).code
            except CurrencyDoesNotExist:
                raise ValueError(f'currency {row["currency"]!r} is not a code like EUR') from None
        compare = _number(row, 'compare_at_price')
        kept = product.compare_at_price if product.pk else None
        if compare is None and kept and str(kept.currency) != currency:
            # A price compares with its compare-at price, and two currencies cannot be compared.
            raise ValueError(f'a new currency {currency} needs a compare_at_price in it too')
        for column, amount in (('price', _number(row, 'price')), ('compare_at_price', compare)):
            if amount is not None:
                setattr(product, column, Money(amount, currency))

    @staticmethod
    def _choice(model, column: str, text: str) -> str:
        allowed = [value for value, _label in model._meta.get_field(column).choices]
        if text.lower() not in allowed:
            raise ValueError(f'{column} {text!r} is not one of {", ".join(allowed)}')
        return text.lower()

    # ── One variant ─────────────────────────────────────────────────────────

    def _variant(self, product, line: dict, names: dict, counts: dict):
        from plugins.installed.catalog.models import ProductVariant
        from plugins.installed.catalog.options import (
            JOIN,
            combination,
            default_price,
            new_variant,
            options_of,
            set_options,
        )

        options = {}
        for n in OPTIONS:
            if value := _text(line, f'option{n}_value'):
                if not names[n]:
                    raise ValueError(f'option{n}_value {value!r} has no option{n}_name')
                options[names[n]] = value
        sku, name = _text(line, 'variant_sku'), _text(line, 'variant_name')
        if not (options or sku or name):
            return None  # only an option's name, or a detail of no variant
        variant = self._find_variant(product, sku, name, options)
        new = variant is None
        if new:
            if not (name or options):
                raise ValueError(
                    f'there is no variant {sku}, and a new one needs a variant_name or options'
                )
            variant = new_variant(
                product,
                name=name or JOIN.join(options.values()),
                sku=sku,
                values=options.values(),
                price=default_price(product),
            )
        elif name:
            variant.name = name[:200]
        if sku:
            variant.sku = sku
        self._fill_variant(product, variant, line)
        variant.save()
        if options:
            mine = {} if new else options_of(variant)
            theirs = {k.casefold(): k for k in mine}
            wanted = {**mine, **{theirs.get(k.casefold(), k): v for k, v in options.items()}}
            if combination(wanted) != combination(mine):
                set_options(variant, wanted)
        key = 'variant_created' if new else 'variant_updated'
        counts[key] = counts.get(key, 0) + 1
        return ProductVariant.objects.get(pk=variant.pk) if new else variant

    @staticmethod
    def _find_variant(product, sku: str, name: str, options: dict):
        from plugins.installed.catalog.models import ProductVariant
        from plugins.installed.catalog.options import combination, options_of

        if sku:
            found = ProductVariant.objects.filter(sku=sku).first()
            if found is not None:
                if found.product_id != product.pk:
                    raise ValueError(f'variant_sku {sku} belongs to another product')
                return found
        mine = list(product.variants.prefetch_related('attribute_values__attribute'))
        if options:
            return next(
                (v for v in mine if combination(options_of(v)) == combination(options)), None
            )
        return next((v for v in mine if v.name.casefold() == name.casefold()), None)

    def _fill_variant(self, product, variant, line: dict) -> None:
        from plugins.installed.catalog.models import ProductVariant

        currency = str(product.price.currency)
        for column in ('price', 'compare_at_price'):
            if (amount := _number(line, f'variant_{column}')) is not None:
                setattr(variant, column, Money(amount, currency))
        if barcode := _text(line, 'variant_barcode'):
            variant.barcode = barcode
        if kind := _text(line, 'variant_type').lower():
            if kind == 'audiobook' and variant.variant_type != 'audiobook':
                raise ValueError(
                    'an audiobook edition is made by narrating the book, not by a file'
                )
            if kind != variant.variant_type:
                variant.variant_type = self._choice(ProductVariant, 'variant_type', kind)
                variant.requires_shipping = kind == 'physical'
        if (weight := _number(line, 'variant_weight')) is not None:
            variant.weight = weight
        for side in SIDES:
            if text := _text(line, f'variant_{side}'):
                setattr(variant, side, clean_shipping(side, text))
        if active := _text(line, 'variant_active'):
            variant.is_active = _yes(active)

    @staticmethod
    def _line_photos(line: dict, variant) -> list[dict]:
        photos = []
        own = _text(line, 'variant_image_url') if variant is not None else ''
        if url := _text(line, 'image_url'):
            photos.append(
                {'url': url, 'alt': _text(line, 'image_alt'), 'gallery': True, 'variant': ''}
            )
        if own:
            photos.append({'url': own, 'alt': '', 'gallery': False, 'variant': str(variant.pk)})
        return photos

    # ── Stock ───────────────────────────────────────────────────────────────

    def _set_stock(self, row: dict, product, variant=None) -> None:
        """The optional ``stock`` column: units on hand, written by inventory."""
        from core.hooks import MorpheusEvents, hook_registry  # noqa: PLC0415

        raw = _text(row, 'stock')
        try:
            quantity = int(Decimal(raw))
        except (InvalidOperation, ValueError, OverflowError):
            quantity = -1
        if quantity < 0:
            self.summary.increment('stock_errored')
            self.summary.errors.append(
                f'{product.sku or product.slug}: stock {raw!r} is not a count'
            )
            return
        written = hook_registry.filter(
            MorpheusEvents.INVENTORY_SET_STOCK,
            False,
            product=product,
            variant=variant,
            quantity=quantity,
            warehouse_code=_text(row, 'warehouse_code'),
            reason='CSV import',
        )
        self.summary.increment('stock_set' if written else 'stock_skipped')


# ── Export ───────────────────────────────────────────────────────────────────


def _plain(value) -> str:
    return '' if value is None else str(value)


def _amount(money) -> str:
    return '' if money is None else str(money.amount)


def _photo_url(image) -> str:
    from core.utils.site import absolutize

    return absolutize(image.image.url) if image is not None and image.image else ''


def _product_cells(p) -> dict:
    return {
        'sku': p.sku or '',
        'name': p.name,
        'product_type': p.product_type,
        'price': _amount(p.price),
        'currency': str(p.price.currency) if p.price is not None else '',
        'status': p.status,
        'short_description': p.short_description or '',
        'description': p.description or '',
        'weight': _plain(p.weight),
        **{f: _plain(getattr(p, f)) for f in SHIPPING_FIELDS},
        'category_slug': p.category.slug if p.category_id else '',
        'is_featured': '1' if p.is_featured else '0',
        'compare_at_price': _amount(p.compare_at_price),
    }


def _variant_cells(v, names: list[str]) -> dict:
    from plugins.installed.catalog.options import options_of

    cells = {
        'variant_name': v.name,
        'variant_sku': v.sku,
        'variant_price': _amount(v.price),
        'variant_compare_at_price': _amount(v.compare_at_price),
        'variant_barcode': v.barcode or '',
        'variant_type': v.variant_type,
        'variant_weight': _plain(v.weight),
        **{f'variant_{side}': _plain(getattr(v, side)) for side in SIDES},
        'variant_active': '1' if v.is_active else '0',
        'variant_image_url': _photo_url(v.image),
    }
    # An option keeps its column through the product, whatever the variant is named.
    for name, value in options_of(v).items():
        if name not in names:
            names.append(name)
        n = names.index(name) + 1
        if n in OPTIONS:
            cells[f'option{n}_name'], cells[f'option{n}_value'] = name, value
    return cells


def _exported_variants(p) -> list:
    """Without the hidden row that only counts stock, and without narrated editions,
    which would come in with nothing to download."""
    from plugins.installed.catalog.variants import has_only_default_variant, is_default_variant

    variants = list(p.variants.all())
    if has_only_default_variant(p, variants):
        variants = [v for v in variants if not is_default_variant(v)]
    return [
        v
        for v in variants
        if v.variant_type != 'audiobook' and (v.is_active or not is_default_variant(v))
    ]


def export_products_csv(*, queryset=None) -> str:
    """Products as a CSV string the importer takes back: each product's first row
    carries its own columns, and each of its rows one variant and one photo."""
    from plugins.installed.catalog.models import Product

    qs = queryset if queryset is not None else Product.objects.all()
    qs = qs.select_related('category').prefetch_related(
        'images', 'variants__image', 'variants__attribute_values__attribute'
    )
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=CSV_FIELDS, restval='')
    writer.writeheader()
    for p in qs.iterator(chunk_size=200):
        names: list[str] = []
        variants = [_variant_cells(v, names) for v in _exported_variants(p)]
        own = {v['variant_image_url'] for v in variants} - {''}
        images = [
            {'image_url': url, 'image_alt': i.alt_text or ''}
            for i in p.images.all()
            # 900 is a variant's own photo: its variant names it.
            if (url := _photo_url(i)) and not (i.sort_order >= 900 and url in own)
        ]
        cells = _product_cells(p)
        for variant, image in zip_longest(variants, images, fillvalue={}):
            writer.writerow({**cells, 'slug': p.slug, **variant, **image})
            cells = {}
        if cells:
            writer.writerow({**cells, 'slug': p.slug})
    return out.getvalue()
