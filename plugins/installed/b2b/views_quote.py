"""``/quotes/<token>/``: a customer reads a quote and accepts or declines it.

A GET changes nothing (email scanners open every link). The token is the access check.
"""

from __future__ import annotations

from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from djmoney.money import Money

#: ``secrets.token_urlsafe(32)``
_TOKEN_LENGTH = 43
#: The address fields asked for; ``True``: needed when something is shipped.
_FIELDS = {
    'first_name': True,
    'last_name': True,
    'line1': True,
    'line2': False,
    'city': True,
    'postal_code': True,
    'phone': False,
}


@never_cache
@require_http_methods(['GET', 'POST'])
def quote(request, token: str):
    from core.i18n.dates import format_day
    from plugins.installed.b2b import quotes
    from plugins.installed.b2b.models import Quote
    from plugins.installed.orders.services import line_ships

    found = None
    if len(token) == _TOKEN_LENGTH and quotes.enabled():
        found = Quote.objects.select_related('account', 'converted_order').filter(token=token)
        found = found.first()
    if found is None:
        raise Http404('Quote not found')
    lines = list(found.lines.select_related('product', 'variant'))
    ships = any(line_ships(line) for line in lines)
    address = {name: (request.POST.get(name) or '').strip()[:200] for name in _FIELDS}
    error = ''

    if request.method == 'POST':
        try:
            if request.POST.get('answer') == 'decline':
                found = quotes.decline(found)
            elif ships and not all(address[name] for name, needed in _FIELDS.items() if needed):
                error = _('Please fill in the delivery address.')
            else:
                order = quotes.accept(
                    found,
                    seen=request.POST.get('version', ''),
                    address=address,
                    user=request.user,
                )
                return redirect(f'/pay/{order.public_token}/')
        except quotes.QuoteError as e:
            error = str(e)
            found.refresh_from_db()
            lines = list(found.lines.select_related('product', 'variant'))

    if found.state == 'converted' and found.converted_order_id:
        state = 'accepted'
    elif quotes.is_expired(found):
        state = 'expired'
    else:
        state = {'draft': 'changing', 'rejected': 'declined'}.get(found.state, 'open')
        if found.state == 'converted':  # its order was deleted
            state = 'expired'
    return render(
        request,
        'b2b/quote.html',
        {
            'quote': found,
            'lines': lines if state != 'changing' else [],
            'state': state,
            'last_day': format_day(found.valid_until) if found.valid_until else '',
            'ships': ships,
            'address': address,
            'country': _country(found),
            'version': quotes.version(found),
            'shipping': Money(found.shipping_amount, found.total.currency)
            if found.shipping_amount
            else None,
            'terms': _terms(found, request.user),
            'error': error,
            'seo_title': _('Quote %(number)s') % {'number': found.quote_number},
        },
    )


def _country(found) -> str:
    from core.utils.countries import country_choices

    place = found.destination or {}
    name = dict(country_choices()).get(place.get('country', ''), '')
    return ', '.join(part for part in (place.get('state'), str(name)) if part)


def _terms(found, user) -> bool:
    """Whether to say that signing in lets this company pay later."""
    from plugins.installed.b2b import net_terms
    from plugins.installed.b2b.models import NetTermsAgreement

    if not net_terms.enabled() or not found.account_id or net_terms.terms_for(user):
        return False
    return NetTermsAgreement.objects.filter(account=found.account_id, is_active=True).exists()
