"""Background work of the importers app."""

from __future__ import annotations

import hashlib
import logging

from celery import shared_task

logger = logging.getLogger('morpheus.importers')


@shared_task(
    name='importers.fetch_images', ignore_result=True, time_limit=1200, soft_time_limit=1140
)
def fetch_images(run_id, product_id: str, photos: list[dict]) -> None:
    """Fetch the photos one product's CSV rows name.

    ``photos``: ``{'url', 'alt', 'gallery': bool, 'variant': pk or ''}``. A photo that
    cannot be fetched is named on the import run and holds nothing up.
    """
    from plugins.installed.catalog.models import Product, ProductVariant  # noqa: PLC0415
    from plugins.installed.catalog.services._helpers import PublishError  # noqa: PLC0415

    product = Product.objects.filter(pk=product_id).first()
    if product is None:
        return
    added, errors = 0, []
    for photo in photos:
        try:
            image, fresh = _photo(product, photo)
        except PublishError as e:
            errors.append(f'{product.slug}: {photo["url"]}: {e}')
            continue
        added += fresh
        if photo['variant']:
            ProductVariant.objects.filter(pk=photo['variant'], product=product).update(image=image)
    if added:
        product.save()  # the feeds and the search index heard of it without its photos
    _note(run_id, added, errors)


def _photo(product, photo: dict):
    """The product's photo for this address, and whether it had to be fetched."""
    from django.db.models import Max  # noqa: PLC0415

    from core.utils.site import absolutize  # noqa: PLC0415
    from plugins.installed.catalog.models import ProductImage  # noqa: PLC0415
    from plugins.installed.catalog.services.images import add_product_image  # noqa: PLC0415
    from plugins.installed.importers.models import SourceMapping  # noqa: PLC0415

    url, alt = photo['url'], photo['alt']
    images = list(product.images.all())
    # One address may be a photo of several products, so the key holds both.
    key = {
        'source': 'csv',
        'source_id': hashlib.sha256(f'{product.pk}|{url}'.encode()).hexdigest(),
        'dest_model': 'ProductImage',
    }
    seen = SourceMapping.objects.filter(**key).values_list('dest_pk', flat=True).first()
    image = next(
        (i for i in images if str(i.pk) == seen or (i.image and absolutize(i.image.url) == url)),
        None,
    )
    if image is not None:
        if alt and image.alt_text != alt:
            image.alt_text = alt[:255]
            image.save(update_fields=['alt_text'])
        return image, False
    # A variant's own photo stands after the gallery, as the variant form puts it.
    order = 900
    if photo['gallery']:
        last = product.images.filter(sort_order__lt=900).aggregate(n=Max('sort_order'))['n']
        order = 0 if last is None else last + 1
    stored = add_product_image(
        slug=product.slug,
        image_url=url,
        alt_text=alt[:255],
        is_primary=photo['gallery'] and not any(i.is_primary for i in images),
        sort_order=order,
    )
    SourceMapping.objects.update_or_create(
        **key,
        defaults={'dest_app': 'catalog', 'dest_pk': stored['id'], 'metadata': {'url': url}},
    )
    return ProductImage.objects.get(pk=stored['id']), True


def _note(run_id, added: int, errors: list[str]) -> None:
    """Write the outcome on the import run; several products' tasks share one."""
    from django.db import transaction  # noqa: PLC0415

    from plugins.installed.importers.models import ImportRun  # noqa: PLC0415

    for error in errors:
        logger.warning('csv import photo: %s', error)
    with transaction.atomic():
        run = ImportRun.objects.select_for_update().filter(pk=run_id).first()
        if run is None:
            return
        if added:
            run.counts = {**run.counts, 'images_added': run.counts.get('images_added', 0) + added}
        run.errors = [*run.errors, *errors]
        run.save(update_fields=['counts', 'errors'])
