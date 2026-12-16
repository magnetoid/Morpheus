"""Duplicate a product: a draft of its own to edit, never a second name for the first.

The copy takes the text, prices, photos, variants, categories, collections and tags.
It leaves out what names or dates the original: its address, SKU and product codes,
its stock, its canonical address and its "was" price (a price the copy never sold at
is no reference price). What other apps keep about the product they copy themselves,
on ``PRODUCT_DUPLICATED``.
"""

from __future__ import annotations

import logging
from pathlib import PurePosixPath

from django.core.files.base import File
from django.db import transaction

from morpheus.core import MorpheusEvents, hook_registry

logger = logging.getLogger('morpheus.catalog')

_PRODUCT_SKIPS = {
    'id',
    'slug',
    'sku',
    'name',
    'status',
    'publish_at',
    'canonical_url',
    'compare_at_price',
    'compare_at_price_currency',
    'digital_file',
    'og_image',
    'twitter_image',
    'structured_data',  # may hold the original's gtin or mpn
    'created_at',
    'updated_at',
}
_VARIANT_SKIPS = {
    'id',
    'product',
    'sku',
    'barcode',
    'compare_at_price',
    'compare_at_price_currency',
    'image',
    'digital_file',
    'created_at',
    'updated_at',
}


class DuplicateError(Exception):
    """Why a product cannot be copied, in words for the merchant."""


def copied_values(instance, skip) -> dict:
    """The instance's own columns as keyword arguments, without ``skip``."""
    return {
        f.name: getattr(instance, f.name)
        for f in instance._meta.concrete_fields
        if f.name not in skip
    }


def copy_file(source, target) -> bool:
    """Store ``source``'s bytes as ``target``'s own file (the row is not saved).

    Never the same name on both: deleting one product's file would delete the other's.
    """
    if not source:
        return False
    try:
        with source.storage.open(source.name, 'rb') as fh:
            target.save(PurePosixPath(source.name).name, File(fh), save=False)
    except OSError:
        logger.warning('duplicate: %s is missing from storage', source.name)
        return False
    return True


def _free(model, field: str, base: str, suffix: str) -> str:
    """``base`` + ``suffix``, numbered until no row has it, within the column's length."""
    limit = model._meta.get_field(field).max_length
    for n in range(1, 1000):
        end = suffix if n == 1 else f'{suffix}-{n}'
        value = f'{base[: limit - len(end)]}{end}'
        if not model.objects.filter(**{field: value}).exists():
            return value
    raise DuplicateError('This product has been copied too many times; rename some of the copies.')


def duplicate_product(product, *, name: str = ''):
    """A draft copy of ``product``. ``name`` defaults to "<name> (copy)"."""
    from plugins.installed.catalog.models import Product, ProductImage, ProductVariant

    if product.product_type == 'service':
        raise DuplicateError(
            f'"{product.name}" is a booking listing: its dates and prices live in the booking '
            'app, so it cannot be copied here.'
        )
    with transaction.atomic():
        copy = Product(
            **copied_values(product, _PRODUCT_SKIPS),
            name=(name or '').strip()[:300] or f'{product.name[:293]} (copy)',
            slug=_free(Product, 'slug', product.slug, '-copy'),
            sku=_free(Product, 'sku', product.sku or product.slug.upper(), '-COPY'),
            status='draft',
        )
        copy_file(product.digital_file, copy.digital_file)
        copy.save()
        copy.additional_categories.set(product.additional_categories.all())
        copy.collections.set(product.collections.all())
        copy.channels.set(product.channels.all())
        copy.tags.set(list(product.tags.names()))
        for row in product.productattribute_set.prefetch_related('values'):
            mine = copy.productattribute_set.create(attribute=row.attribute)
            mine.values.set(row.values.all())

        images = {}
        for image in product.images.all():
            mine = ProductImage(
                product=copy,
                alt_text=image.alt_text,
                is_primary=image.is_primary,
                sort_order=image.sort_order,
            )
            if copy_file(image.image, mine.image):
                mine.save()
                images[image.pk] = mine

        # An audiobook edition is narrated for its own product; a copy of the row
        # would be an edition with nothing to download.
        for variant in product.variants.exclude(variant_type='audiobook'):
            mine = ProductVariant(
                product=copy,
                **copied_values(variant, _VARIANT_SKIPS),
                sku=_free(ProductVariant, 'sku', variant.sku, '-COPY'),
                image=images.get(variant.image_id),
            )
            copy_file(variant.digital_file, mine.digital_file)
            mine.save()
            mine.attribute_values.set(variant.attribute_values.all())

    hook_registry.fire(MorpheusEvents.PRODUCT_DUPLICATED, source=product, product=copy)
    # Once more, now that the photos and the other apps' data are there: the search
    # index and the rest heard of the copy when it was an empty row.
    copy.save()
    return copy
