"""Where a book may be sold, as the shopper sees it (v0.205.0).

The product page's block (slot ``pdp_below_price``) says the rule, the same for every
visitor, so the page stays cacheable. Its script asks ``sale_check`` for the visitor's
own country (Cloudflare's CF-IPCountry), which is never cached, and disables the cart
button while a download that may not be sold there is chosen. The cart and the order
refuse it anyway (core/sale_countries.py); this only says so before the click.
"""

from __future__ import annotations

from django.http import HttpRequest, JsonResponse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET

from core.sale_countries import (
    NotSoldInCountry,
    connection_country,
    country_name,
    rule_for,
    sold_in,
)
from core.storefront_cache import keep_private


def _product(product):
    from plugins.installed.catalog.models import Product  # noqa: PLC0415

    # The product page hands blocks the GraphQL product dict, not the model.
    if isinstance(product, dict):
        pk = product.get('id')
        return Product.objects.filter(pk=pk).first() if pk else None
    return product if isinstance(product, Product) else None


def block_context(product) -> dict | None:
    """What the block shows, or None when the product is sold everywhere."""
    row = _product(product)
    if row is None:
        return None
    rule = rule_for(row.pk)
    if rule is None or rule.rule == 'everywhere':
        return None
    names = ', '.join(sorted(country_name(code) for code in rule.countries))
    if rule.rule == 'only':
        text = _('Sold in: %(countries)s') % {'countries': names} if names else ''
        text = text or _('Not sold in any country yet')
    else:
        text = _('Not sold in: %(countries)s') % {'countries': names}
    active = [v for v in row.variants.all() if getattr(v, 'is_active', True)]
    downloads = [str(v.pk) for v in active if not getattr(v, 'requires_shipping', True)]
    return {
        'text': text,
        'product_id': str(row.pk),
        'download_variants': ','.join(downloads),
        'product_is_download': not active and not getattr(row, 'requires_shipping', True),
    }


@require_GET
def sale_check(request: HttpRequest, product_id) -> JsonResponse:
    """``{sold, country, message}`` for this visitor's connection; never cached."""
    from plugins.installed.catalog.models import Product  # noqa: PLC0415

    keep_private(request)
    product = Product.objects.filter(pk=product_id).only('pk', 'name').first()
    country = connection_country(request)
    rule = rule_for(product.pk) if product is not None else None
    sold = sold_in(rule, country)
    message = '' if sold else str(NotSoldInCountry(product.name, country))
    response = JsonResponse({'sold': sold, 'country': country, 'message': message})
    response['Cache-Control'] = 'private, no-store'
    return response
