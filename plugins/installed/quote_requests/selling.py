"""Which products are sold by quote (v0.228.0).

A product is sold by quote when the merchant marked it, or when the store sells everything
by quote (``sell_by_quote = 'all'``). A service is never: it has its own booking flow. Price
never decides it, because a variable product stores 0 on the product itself.
"""

from __future__ import annotations


def _mode() -> str:
    from plugins.registry import app_registry

    plugin = app_registry.get('quote_requests')
    mode = plugin.get_config_value('sell_by_quote', 'marked') if plugin else 'marked'
    return mode if mode in ('marked', 'all') else 'marked'


def sold_by_quote(product_id) -> bool:
    from plugins.installed.catalog.models import Product
    from plugins.installed.quote_requests.models import QuoteProduct

    from django.core.exceptions import ValidationError

    try:
        row = Product.objects.filter(pk=product_id).values_list('product_type', flat=True).first()
    except (ValidationError, ValueError):
        return False
    if row is None or row == 'service':
        return False
    if _mode() == 'all':
        return True
    return QuoteProduct.objects.filter(product_id=product_id).exists()


def mark(product, on: bool) -> bool:
    """Mark or unmark the product; returns whether it is marked now."""
    from plugins.installed.quote_requests.models import QuoteProduct

    if on:
        QuoteProduct.objects.get_or_create(product=product)
    else:
        QuoteProduct.objects.filter(product=product).delete()
    return bool(on)
