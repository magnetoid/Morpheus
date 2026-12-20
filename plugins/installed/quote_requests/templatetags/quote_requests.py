"""``{% quote_request_form product %}``: the form, with its countries (v0.228.0).

Since v0.230.0 the form is also a dialog: ``{% quote_request_button product %}`` under the
price and ``{% quote_request_dialog %}`` once per page, while ``display.mode()`` says so.
"""

from __future__ import annotations

from django import template

register = template.Library()


def _pk(product):
    if isinstance(product, dict):
        return str(product.get('id') or product.get('_id') or '')
    return str(getattr(product, 'pk', '') or '')


def _form(context, *, product_id='', product_name='', choices=None, error='', values=None) -> dict:
    from core.utils.countries import country_choices
    from plugins.installed.quote_requests.models import QuoteRequest

    return {
        'show': True,
        'product_id': product_id,
        'product_name': product_name,
        'choices': choices,
        'countries': country_choices(),
        'uses': QuoteRequest.USE_CHOICES,
        'error': error,
        'values': values or {},
        'request': context.get('request'),
        'csrf_token': context.get('csrf_token'),
    }


@register.inclusion_tag('quote_requests/_form.html', takes_context=True)
def quote_request_form(context, product, error='', values=None):
    """The form for one product, where the page puts it."""
    from core.quote_only import by_quote

    name = product.get('name') if isinstance(product, dict) else product.name
    form = _form(context, product_id=_pk(product), product_name=name, error=error, values=values)
    form['show'] = by_quote(product)
    return form


@register.inclusion_tag('quote_requests/_form.html', takes_context=True)
def quote_request_chooser(context, chosen='', error='', values=None):
    """The form with a product picker: the dialog's, and the form's own page."""
    from plugins.installed.quote_requests.selling import quote_products

    choices = quote_products(include=str(chosen or ''))
    form = _form(context, product_id=str(chosen or ''), choices=choices, error=error, values=values)
    form['show'] = bool(choices)
    return form


@register.simple_tag
def quote_form_display() -> str:
    from plugins.installed.quote_requests import display

    return display.mode()


@register.inclusion_tag('quote_requests/_button.html')
def quote_request_button(product):
    """Under the price in dialog mode: the button that opens the dialog. Without
    scripts it is a link to the form's own page."""
    from core.quote_only import by_quote

    return {'show': by_quote(product), 'product_id': _pk(product)}


@register.inclusion_tag('quote_requests/_dialog.html', takes_context=True)
def quote_request_dialog(context):
    """One dialog per page, in dialog mode, while something is sold by quote."""
    from core.quote_only import by_quote
    from plugins.installed.quote_requests import display
    from plugins.installed.quote_requests.selling import quote_products

    if display.mode() != 'dialog' or not quote_products(limit=1):
        return {'show': False}
    product = context.get('product')
    chosen = _pk(product) if product and by_quote(product) else ''
    return {
        'show': True,
        'chosen': chosen,
        'request': context.get('request'),
        'csrf_token': context.get('csrf_token'),
        'csp_nonce': context.get('csp_nonce'),
    }
