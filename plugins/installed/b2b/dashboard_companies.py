"""Companies in the dashboard (Customers → Companies): who buys, and on what terms."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone

from core.authz import require_capability

AGENT_TOOLS = {
    'companies': 'b2b.set_company',
    'company_detail': 'b2b.set_company',
}

_LIST = '/dashboard/apps/b2b/companies/'


def _warn_unknown(request, unknown) -> None:
    if unknown:
        messages.warning(
            request,
            f'No customer account uses {", ".join(unknown)}. Ask them to sign up in the shop, '
            'then add them here.',
        )


@staff_member_required
@require_capability('b2b.write')
def companies(request):
    """Every company, and the form that adds one."""
    from plugins.installed.b2b import companies as service
    from plugins.installed.crm.models import Account

    if request.method == 'POST':
        try:
            company, unknown = service.save_company(
                request.POST.get('company', ''), request.POST.get('emails', '')
            )
        except service.CompanyError as e:
            messages.error(request, str(e))
            return HttpResponseRedirect(f'{_LIST}?add=1')
        _warn_unknown(request, unknown)
        return HttpResponseRedirect(reverse('b2b_dashboard:company_detail', args=[company.pk]))
    rows = (
        Account.objects.select_related('net_terms')
        .prefetch_related('price_lists')
        .annotate(people=Count('customers'))
        .order_by('name')[:500]
    )
    return render(request, 'b2b/dashboard/companies.html', {'companies': rows})


def _handle_post(request, company) -> None:
    from plugins.installed.b2b import companies as service
    from plugins.installed.b2b import net_terms
    from plugins.installed.b2b.quotes import QuoteError, read_amount

    action, post = request.POST.get('action', ''), request.POST
    try:
        if action == 'add_people':
            unknown = service.add_people(company, post.get('emails', ''))
            _warn_unknown(request, unknown)
            if len(unknown) < len(service.split_emails(post.get('emails', ''))):
                messages.success(request, 'Buyers added.')
        elif action == 'remove_person':
            if service.remove_people(company, post.get('email', '')):
                messages.success(request, 'They no longer buy for this company.')
        elif action == 'terms':
            typed = (post.get('credit_limit') or '').strip()
            net_terms.set_terms(
                company,
                days=int(post.get('net_days') or 0),
                limit=read_amount(typed, 'credit limit') if typed else None,
                active=post.get('is_active') == 'on',
            )
            messages.success(request, 'Payment terms saved.')
    except (net_terms.TermsError, QuoteError) as e:
        messages.error(request, str(e))
    except ValueError:
        messages.error(request, 'Choose 15, 30, 45, 60 or 90 days.')


@staff_member_required
@require_capability('b2b.write')
def company_detail(request, account_id):
    """One company: its buyers, its price lists, its terms and what it owes."""
    from core.auth import verified
    from core.pricing import store_currency
    from plugins.installed.b2b import net_terms
    from plugins.installed.b2b.models import NetTermsAgreement
    from plugins.installed.crm.models import Account

    company = get_object_or_404(Account, pk=account_id)
    if request.method == 'POST':
        _handle_post(request, company)
        return HttpResponseRedirect(request.path)
    agreement = NetTermsAgreement.objects.filter(account=company).first()
    currency = str(agreement.credit_limit.currency) if agreement and agreement.credit_limit else ''
    today = timezone.localdate()
    owing = [
        {'order': order, 'due': due, 'overdue': bool(due and due < today)}
        for order in net_terms.unpaid_orders(company)
        for due in [net_terms.due_date(order)]
    ]
    return render(
        request,
        'b2b/dashboard/company_detail.html',
        {
            'company': company,
            'people': [
                {'email': p.email, 'confirmed': verified.is_verified(p)}
                for p in company.customers.order_by('email')
            ],
            'agreement': agreement,
            'day_choices': NetTermsAgreement.NET_DAYS_CHOICES,
            'owing': owing,
            'owed': net_terms.owed(company, currency or store_currency()),
            'currency': currency or store_currency(),
            'terms_off': not net_terms.enabled(),
            'breadcrumb_trail': [{'label': company.name}],
        },
    )
