"""The public "Request a quote" form: its answer (v0.228.0) and its own page (v0.230.0)."""

from __future__ import annotations

from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from core import bot_check
from core.quote_only import by_quote

_PER_HOUR = 5


def _throttled(request) -> bool:
    from core.ratelimit import client_ip
    from core.utils.rate_limit import RateLimitExceeded, check_and_consume

    try:
        check_and_consume(
            key=f'quote_request:{client_ip(request)}', max_per_window=_PER_HOUR, window_seconds=3600
        )
    except RateLimitExceeded:
        return True
    return False


def _product(product_id):
    from django.core.exceptions import ValidationError

    from plugins.installed.catalog.models import Product

    try:
        product = Product.objects.filter(pk=product_id, status='active').first()
    except (ValidationError, ValueError):
        product = None
    if product is None or not by_quote(product):
        raise Http404
    return product


def _form_page(request):
    """The form as a page of its own, with a product picker: where the dialog's button
    leads without scripts. `?product=` picks one."""
    from plugins.installed.quote_requests.selling import quote_products

    chosen = request.GET.get('product') or ''
    choices = dict(quote_products(include=chosen))
    if not choices:
        raise Http404
    return render(
        request,
        'quote_requests/request.html',
        {
            'chosen': chosen if chosen in choices else '',
            'seo_title': 'Request a quote',
            'seo_noindex_reason': 'a form',
        },
    )


@require_http_methods(['GET', 'POST'])
def submit(request):
    from plugins.installed.quote_requests import services
    from plugins.registry import app_registry

    if not app_registry.is_active('quote_requests'):
        raise Http404
    if request.method == 'GET':
        return _form_page(request)
    product = _product(request.POST.get('product_id'))
    error = ''
    status = 400
    if not bot_check.passes(request, 'quote'):
        error = str(bot_check.REFUSED)
    elif _throttled(request):
        error = 'You have sent several requests already. Please try again in an hour.'
        status = 429
    else:
        try:
            answers = services.clean(request.POST)
        except services.RequestError as refused:
            error = str(refused)
        else:
            services.request_quote(
                product=product,
                answers=answers,
                page_url=request.META.get('HTTP_REFERER', '')[:500],
                request=request,
            )
            return redirect('quote_requests:sent')
    return render(
        request,
        'quote_requests/request.html',
        {'product': product, 'error': error, 'values': request.POST, 'seo_title': product.name},
        status=status,
    )


def sent(request):
    from plugins.registry import app_registry

    if not app_registry.is_active('quote_requests'):
        raise Http404
    return render(request, 'quote_requests/sent.html', {'seo_title': 'Request sent'})
