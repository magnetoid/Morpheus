"""``{% quote_request_form product %}``: the form, with its countries (v0.228.0)."""

from __future__ import annotations

from django import template

register = template.Library()


@register.inclusion_tag('quote_requests/_form.html', takes_context=True)
def quote_request_form(context, product, error='', values=None):
    from core.quote_only import by_quote
    from core.utils.countries import country_choices
    from plugins.installed.quote_requests.models import QuoteRequest

    pk = product.get('id') or product.get('_id') if isinstance(product, dict) else product.pk
    return {
        'show': by_quote(product),
        'product_id': pk,
        'product_name': product.get('name') if isinstance(product, dict) else product.name,
        'countries': country_choices(),
        'uses': QuoteRequest.USE_CHOICES,
        'error': error,
        'values': values or {},
        'request': context.get('request'),
        'csrf_token': context.get('csrf_token'),
    }
