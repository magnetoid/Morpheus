"""A product's 3D model: one ``.glb`` file shoppers turn on its page and, on a phone,
see in their own room at its real size."""

from __future__ import annotations

import uuid

from django.utils.text import slugify

from morpheus.app import models


def model_upload_to(instance, filename: str) -> str:
    """``products/3d/<product name>-<6 random hex>.glb``. The random part gives every upload
    an address no file had before: browsers and a CDN remember one for a month."""
    name = slugify(instance.product.name)[:60] or 'model'
    return f'products/3d/{name}-{uuid.uuid4().hex[:6]}.glb'


class Asset3D(models.Model):
    product = models.OneToOneField(
        'catalog.Product',
        on_delete=models.CASCADE,
        related_name='asset_3d',
    )
    glb_file = models.FileField(upload_to=model_upload_to, blank=True, null=True)
    # The three addresses below were never written or shown by any release.
    glb_url = models.URLField(blank=True, help_text='.glb for Android Scene Viewer')
    usdz_url = models.URLField(blank=True, help_text='.usdz for iOS Quick Look')
    poster_url = models.URLField(
        blank=True, help_text='Static poster shown when the device cannot render AR'
    )
    glb_size_bytes = models.PositiveIntegerField(default=0, help_text='Size of the stored file')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = '3D / AR asset'
        verbose_name_plural = '3D / AR assets'

    def __str__(self) -> str:
        return f'3D asset for {self.product.sku or self.product_id}'


class ShoppableVideo(models.Model):
    """Kept for its table only: no release ever wrote or showed one."""

    product = models.ForeignKey(
        'catalog.Product',
        on_delete=models.CASCADE,
        related_name='shoppable_videos',
    )
    video_url = models.URLField()
    # A list of {time_seconds, product_slug} pairs as JSON.
    # Markers render in the storefront as inline product cards.
    markers_json = models.TextField(default='[]', blank=True)
    poster_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'Shoppable video for {self.product.sku or self.product_id}'
