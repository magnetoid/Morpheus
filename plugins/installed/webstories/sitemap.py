"""The store's stories in the sitemap, listed by the app that serves them."""

from __future__ import annotations

from urllib.parse import urljoin

from core.utils.site import site_base_url


def contribute_sitemap_urls(value, **kwargs):
    """SITEMAP_URLS subscriber: one ``/story/<slug>/`` per story search may index.

    Stories are standalone and self-canonical (no ``rel='amphtml'`` pairing from the
    product page), so listing them is what gets them into Google's Web Stories surface.
    """
    from plugins.installed.webstories.models import WebStory  # noqa: PLC0415

    entries = list(value or [])
    base = site_base_url()
    rows = (
        WebStory.objects.filter(is_published=True, product__status='active')
        .select_related('product')
        .only(
            'updated_at',
            'is_published',
            'in_search',
            'panels',
            'product__slug',
            'product__noindex',
        )
    )
    entries += [
        {
            'loc': urljoin(base, f'/story/{story.product.slug}/'),
            'lastmod': story.updated_at,
            'changefreq': 'weekly',
            'priority': '0.5',
        }
        for story in rows
        # The same rule the story page's robots meta reads.
        if story.is_indexable
    ]
    return entries
