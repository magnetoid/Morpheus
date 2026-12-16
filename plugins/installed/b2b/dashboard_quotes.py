"""Quotes in the dashboard (Orders → Quotes)."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from djmoney.money import Money

from core.authz import require_capability

AGENT_TOOLS = {
    'quotes': 'b2b.save_quote',
    'quote_detail': 'b2b.save_quote',
}

_LIST = '/dashboard/apps/b2b/quotes/'


@staff_member_required
@require_capability('b2b.write')
def quotes(request):
    """Every quote, newest first, and the form that starts one."""
    from plugins.installed.b2b import companies
    from plugins.installed.b2b import quotes as service
    from plugins.installed.b2b.models import Quote
    from plugins.installed.crm.models import Account

    if request.method == 'POST':
        try:
            made = service.create_quote(
                company=request.POST.get('company', ''),
                email=request.POST.get('email', ''),
                owner=request.user,
            )
        except (service.QuoteError, companies.CompanyError) as e:
            messages.error(request, str(e))
            return HttpResponseRedirect(f'{_LIST}?add=1')
        return HttpResponseRedirect(reverse('b2b_dashboard:quote_detail', args=[made.pk]))
    service.expire_due()
    return render(
        request,
        'b2b/dashboard/quotes.html',
        {
            'quotes': Quote.objects.select_related('account', 'converted_order')[:200],
            'known_companies': Account.objects.order_by('name').values_list('name', flat=True)[
                :500
            ],
            'quotes_off': not service.enabled(),
        },
    )


def _details(post) -> dict:
    from plugins.installed.b2b import companies

    name = (post.get('company') or '').strip()
    return {
        'account': companies.save_company(name)[0] if name else None,
        'email': post.get('email', ''),
        'country': post.get('country', ''),
        'state': post.get('state', ''),
        'shipping': post.get('shipping', ''),
        'discount': post.get('discount', ''),
        'valid_until': post.get('valid_until', ''),
        'note': post.get('note', ''),
        'internal_note': post.get('internal_note', ''),
    }


def _handle_post(request, quote) -> None:
    from plugins.installed.b2b import companies
    from plugins.installed.b2b import quotes as service

    action, post = request.POST.get('action', ''), request.POST
    try:
        if action == 'details':
            service.update(quote, **_details(post))
            messages.success(request, 'Saved.')
        elif action == 'add_line':
            service.add_line(
                quote,
                sku=post.get('sku', ''),
                description=post.get('description', ''),
                price=post.get('price', ''),
                quantity=post.get('quantity', '1'),
            )
            messages.success(request, 'Line added.')
        elif action == 'remove_line':
            service.remove_line(quote, post.get('line_id', ''))
            messages.success(request, 'Line removed.')
        elif action == 'send':
            sent = service.send(quote)
            messages.success(request, f'Quote emailed to {sent.contact_email}.')
        elif action == 'reopen':
            service.reopen(quote)
            messages.success(request, 'You can change the quote again. Send it when it is ready.')
    except (service.QuoteError, companies.CompanyError) as e:
        messages.error(request, str(e))
    except (ValueError, ValidationError):  # an id that is no id
        messages.error(request, 'That line is no longer here.')


@staff_member_required
@require_capability('b2b.write')
def quote_detail(request, quote_id):
    """One quote: its lines, its details, and sending it."""
    from core.utils.countries import country_choices
    from plugins.installed.b2b import quotes as service
    from plugins.installed.b2b.models import Quote
    from plugins.installed.crm.models import Account

    quote = get_object_or_404(Quote, pk=quote_id)
    if request.method == 'POST':
        _handle_post(request, quote)
        return HttpResponseRedirect(request.path)
    service.expire_due()
    quote = Quote.objects.select_related('account', 'converted_order').get(pk=quote.pk)
    return render(
        request,
        'b2b/dashboard/quote_detail.html',
        {
            'quote': quote,
            'lines': list(quote.lines.select_related('product', 'variant')),
            'editable': quote.state == 'draft',
            'waiting': quote.state in service.OPEN,
            'shipping': Money(quote.shipping_amount, quote.total.currency)
            if quote.shipping_amount
            else None,
            'place': quote.destination or {},
            'countries': country_choices('en'),
            'quote_url': service.quote_url(quote),
            'quotes_off': not service.enabled(),
            'known_companies': Account.objects.order_by('name').values_list('name', flat=True)[
                :500
            ],
            'breadcrumb_trail': [{'label': quote.quote_number}],
        },
    )
