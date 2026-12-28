from __future__ import annotations

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.media_3d.glb import _drop_file
from plugins.installed.media_3d.models import Asset3D


@receiver(post_delete, sender=Asset3D, dispatch_uid='media_3d.drop_file')
def drop_file(sender, instance, **kwargs):
    _drop_file(instance)


@receiver(post_save, sender=Asset3D, dispatch_uid='media_3d.page_changed')
@receiver(post_delete, sender=Asset3D, dispatch_uid='media_3d.page_changed')
def page_changed(sender, instance, **kwargs):
    """A page kept at the edge names a file that is gone: have it fetched again. No product
    row changes with a model, so PRODUCT_UPDATED never says so."""
    if not instance.glb_file:
        return  # the empty row a first model is saved into
    path = f'/products/{instance.product.slug}/'
    transaction.on_commit(
        lambda: hook_registry.fire(
            MorpheusEvents.EDGE_PURGE_URLS, urls=[path], reason='media_3d.model'
        )
    )
