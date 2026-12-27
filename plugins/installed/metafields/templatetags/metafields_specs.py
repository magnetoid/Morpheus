"""What a product page shows from its custom fields, for the blocks in
``templates/metafields/blocks/``."""

from __future__ import annotations

from django import template

from plugins.installed.metafields import size_drawing as drawing
from plugins.installed.metafields import specs

register = template.Library()


@register.simple_tag
def product_specs(product) -> list[dict]:
    return specs.product_specs(product)


@register.simple_tag
def product_rows(product, namespace: str) -> list[dict]:
    """``{% product_rows product 'box' as rows %}``: `specs`, `box` or `needs`."""
    return specs.product_rows(product, namespace)


@register.simple_tag
def key_specs(product) -> list[dict]:
    return specs.key_specs(product)


@register.simple_tag
def product_comparison(product) -> dict | None:
    return specs.comparison(product)


@register.simple_tag
def size_drawing(product) -> dict | None:
    return drawing.size_drawing(product)
