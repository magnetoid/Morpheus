"""``{% product_specs product as specs %}`` for the specifications block."""

from __future__ import annotations

from django import template

from plugins.installed.metafields.specs import product_specs as _product_specs

register = template.Library()


@register.simple_tag
def product_specs(product) -> list[dict]:
    return _product_specs(product)
