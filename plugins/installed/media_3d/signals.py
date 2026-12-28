from __future__ import annotations

from django.db.models.signals import post_delete
from django.dispatch import receiver

from plugins.installed.media_3d.glb import _drop_file
from plugins.installed.media_3d.models import Asset3D


@receiver(post_delete, sender=Asset3D, dispatch_uid='media_3d.drop_file')
def drop_file(sender, instance, **kwargs):
    _drop_file(instance)
