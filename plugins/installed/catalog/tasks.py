"""Celery entry point for the catalog app.

Autodiscovery imports only ``<installed app>.tasks``, so the Typesense sync
tasks in ``search/tasks.py`` were never registered in the worker: every
``upsert_product_task.delay()`` from a product save was rejected as
NotRegistered. Importing them here registers them at worker boot.
"""

from __future__ import annotations

from celery import shared_task

from plugins.installed.catalog.search.tasks import (  # noqa: F401
    delete_product_task,
    reindex_all_task,
    upsert_product_task,
)


@shared_task(
    name='catalog.refresh_search_text', ignore_result=True, time_limit=1800, soft_time_limit=1700
)
def refresh_search_text() -> int:
    """Rewrite every product's search words (R16). Nightly, because a tag change or a
    `QuerySet.update()` skips the save that rewrites them."""
    from plugins.installed.catalog.search.fulltext import refresh_all  # noqa: PLC0415

    return refresh_all()


@shared_task(name='catalog.publish_due', ignore_result=True, time_limit=300, soft_time_limit=240)
def publish_due() -> int:
    """Publish every draft whose date has come. Each is saved on its own, so the other
    apps hear of it (PRODUCT_UPDATED) and one that fails holds nothing up."""
    import logging  # noqa: PLC0415

    from django.db import transaction  # noqa: PLC0415
    from django.utils import timezone  # noqa: PLC0415

    from plugins.installed.catalog.models import Product  # noqa: PLC0415

    due = Product.objects.filter(status='draft', publish_at__lte=timezone.now())
    published = 0
    for pk in list(due.values_list('pk', flat=True)):
        try:
            with transaction.atomic():
                # Asked again under the lock: the merchant may just have moved the date.
                product = due.select_for_update(of=('self',)).filter(pk=pk).first()
                if product is None:
                    continue
                product.status = 'active'  # save() drops the date with the draft
                product.save(update_fields=['status', 'updated_at'])
                published += 1
        except Exception:
            logging.getLogger('morpheus.catalog').exception('could not publish product %s', pk)
    return published
