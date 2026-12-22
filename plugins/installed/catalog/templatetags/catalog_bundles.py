"""`{% load catalog_bundles %}`: what a bundle holds, for the product page's block
(``catalog/blocks/bundle_contents.html``)."""

from __future__ import annotations

from django import template

from plugins.installed.catalog.bundles import components
from plugins.installed.catalog.models import Product

register = template.Library()


@register.simple_tag
def bundle_contents(product) -> list[dict]:
    """``{name, url, quantity}`` per line of a bundle; [] for anything else. A
    component that is not on sale is named without a link."""
    if isinstance(product, dict):  # the PDP hands blocks the GraphQL product dict
        if product.get('productType', 'bundle') != 'bundle' or not product.get('id'):
            return []
        product = Product.objects.filter(pk=product['id']).first()
    if not isinstance(product, Product):
        return []
    rows = []
    for line in components(product):
        name = line.product.name
        if line.variant is not None and line.variant.name:
            name = f'{name} ({line.variant.name})'
        rows.append(
            {
                'name': name,
                'url': f'/products/{line.product.slug}/' if line.product.status == 'active' else '',
                'quantity': line.quantity,
            }
        )
    return rows
