"""Which products are sold by quote (v0.228.0).

A product is sold by quote when the merchant marked it, or when the store sells everything
by quote (``sell_by_quote = 'all'``); ``'none'`` sells every product at its price and keeps
the marks for later. A service is never: it has its own booking flow. Price
never decides it, because a variable product stores 0 on the product itself.
"""

from __future__ import annotations


def _mode() -> str:
    from plugins.registry import app_registry

    plugin = app_registry.get('quote_requests')
    mode = plugin.get_config_value('sell_by_quote', 'marked') if plugin else 'marked'
    return mode if mode in ('marked', 'all', 'none') else 'marked'


def sold_by_quote(product_id) -> bool:
    from django.core.exceptions import ValidationError

    from plugins.installed.catalog.models import Product
    from plugins.installed.quote_requests.models import QuoteProduct

    try:
        row = Product.objects.filter(pk=product_id).values_list('product_type', flat=True).first()
    except (ValidationError, ValueError):
        return False
    if row is None or row == 'service':
        return False
    if _mode() != 'marked':
        return _mode() == 'all'
    return QuoteProduct.objects.filter(product_id=product_id).exists()


def all_sold_by_quote() -> dict:
    """Every product sold by quote, for a feed: {'all': bool, 'ids': [pk, ...]}."""
    from plugins.installed.quote_requests.models import QuoteProduct

    if _mode() != 'marked':
        return {'all': _mode() == 'all', 'ids': []}
    return {'all': False, 'ids': list(QuoteProduct.objects.values_list('product_id', flat=True))}


def quote_products(limit: int = 200, include: str = '') -> list[tuple[str, str]]:
    """The products a visitor can ask a quote for, as (id, name), by name: live goods
    sold by quote. The dialog's product picker and the form's own page list these.

    A long catalogue is cut at `limit`, but `include` (the product the visitor is
    looking at, or followed a button from) is always in the list, so its own request
    button never leads to a picker without it."""
    from django.core.exceptions import ValidationError

    from plugins.installed.catalog.models import Product
    from plugins.installed.quote_requests.models import QuoteProduct

    products = Product.objects.shoppable()
    if _mode() == 'none':
        return []
    if _mode() != 'all':
        products = products.filter(pk__in=QuoteProduct.objects.values('product_id'))
    rows = [
        (str(pk), name) for pk, name in products.order_by('name').values_list('pk', 'name')[:limit]
    ]
    if include and include not in {pk for pk, _ in rows}:
        try:
            extra = products.filter(pk=include).values_list('pk', 'name').first()
        except (ValidationError, ValueError):
            extra = None
        if extra:
            rows.insert(0, (str(extra[0]), extra[1]))
    return rows


def mark(product, on: bool) -> bool:
    """Mark or unmark the product; returns whether it is marked now."""
    from plugins.installed.quote_requests.models import QuoteProduct

    if on:
        QuoteProduct.objects.get_or_create(product=product)
    else:
        QuoteProduct.objects.filter(product=product).delete()
    return bool(on)
