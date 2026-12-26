"""`{% load catalog_lines %}`: a shop's categories as picture cards for a theme's home page."""

from __future__ import annotations

from django import template
from django.core.cache import cache

register = template.Library()

_TTL = 300


@register.simple_tag
def category_cards(categories) -> list[dict]:
    """``{name, slug, url, image, count, examples}`` for each of ``categories`` (rows
    with a ``slug``, in their order) that has something on sale in it or below it.

    The picture is the category's own, else a product's from it, so a theme never
    shows an empty tile for a category the merchant gave no picture. Kept five
    minutes: a home page asks on every view.
    """
    slugs = [_slug(c) for c in categories or []]
    slugs = [s for s in slugs if s]
    key = 'catalog:category_cards:v1:' + ','.join(slugs)
    cards = cache.get(key)
    if cards is None:
        cards = _cards(slugs)
        cache.set(key, cards, _TTL)
    return cards


def _slug(row) -> str:
    return (row.get('slug') if isinstance(row, dict) else getattr(row, 'slug', '')) or ''


def _cards(slugs: list[str]) -> list[dict]:
    from plugins.installed.catalog.category_tree import in_categories
    from plugins.installed.catalog.models import Category, Product, ProductImage

    found = {c.slug: c for c in Category.objects.filter(slug__in=slugs, is_active=True)}
    cards = []
    for slug in slugs:
        category = found.get(slug)
        if category is None:
            continue
        ids = list(
            Product.objects.shoppable()
            .filter(in_categories([category]))
            .order_by('-is_featured', 'name')
            .values_list('pk', 'name')
            .distinct()
        )
        if not ids:
            continue
        image = category.image.url if category.image else ''
        if not image:
            photo = (
                ProductImage.objects.filter(product__in=[pk for pk, _ in ids])
                .order_by('-product__is_featured', '-is_primary', 'product__name')
                .first()
            )
            image = photo.image.url if photo else ''
        cards.append(
            {
                'name': category.name,
                'slug': slug,
                'url': f'/category/{slug}/',
                'description': category.description,
                'image': image,
                'count': len(ids),
                'examples': [name for _, name in ids[:3]],
            }
        )
    return cards
