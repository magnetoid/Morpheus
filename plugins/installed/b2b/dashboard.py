"""B2B dashboard pages (admin-only).

Price lists, the prices on each and the companies that pay them. Every write goes
through ``price_lists.py``, which Linda's tools call too.
"""

from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from core.authz import require_capability
from morpheus.app import dashboard_trail

logger = logging.getLogger('morpheus.b2b')


def _trail(*items):
    return dashboard_trail('B2B', '/dashboard/apps/b2b/pricelists/', *items)


@staff_member_required
@require_capability('b2b.write')
def pricelists(request):
    """List PriceLists + form to create a new one."""
    from plugins.installed.b2b.models import PriceList  # noqa: PLC0415

    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        description = (request.POST.get('description') or '').strip()
        is_default = request.POST.get('is_default') == 'on'
        if not name:
            messages.error(request, 'Name is required.')
        elif PriceList.objects.filter(name=name).exists():
            messages.error(request, f'A price list named "{name}" already exists.')
        else:
            pl = PriceList.objects.create(
                name=name,
                description=description,
                is_default=is_default,
            )
            messages.success(request, f'Created price list "{pl.name}".')
            return HttpResponseRedirect(reverse('b2b_dashboard:pricelist_detail', args=[pl.id]))
        return HttpResponseRedirect(request.path)

    rows = list(PriceList.objects.all()[:200])
    return render(
        request,
        'b2b/dashboard/pricelists.html',
        {
            'pricelists': rows,
            'active_nav': 'b2b',
            'breadcrumb_trail': _trail({'label': 'Price lists'}),
        },
    )


def _handle_post(request, pricelist) -> None:
    """One form of the price-list page: a price, or a company."""
    from plugins.installed.b2b import price_lists  # noqa: PLC0415

    action = request.POST.get('action', '')
    try:
        if action == 'add_item':
            product, edition = price_lists.find_sku(request.POST.get('sku', ''))
            amount = price_lists.read_price(request.POST.get('price', ''))
            row = price_lists.set_price(pricelist, product, edition, amount)
            messages.success(request, f'{product.name} costs {row.price} on this list.')
        elif action == 'delete_item':
            pricelist.items.filter(pk=request.POST.get('item_id', '')).delete()
            messages.success(request, 'Price removed.')
        elif action == 'add_company':
            company, unknown = price_lists.add_company(
                pricelist, request.POST.get('company', ''), request.POST.get('emails', '')
            )
            messages.success(request, f'{company.name} is on this list.')
            if unknown:
                messages.warning(
                    request,
                    f'No customer account uses {", ".join(unknown)}. Ask them to sign up in '
                    'the shop, then add them here.',
                )
        elif action == 'remove_company':
            pricelist.accounts.remove(*pricelist.accounts.filter(pk=request.POST.get('account_id')))
            messages.success(request, 'Company taken off this list.')
    except price_lists.PriceListError as e:
        messages.error(request, str(e))
    except (ValueError, ValidationError):  # an id that is no id
        messages.error(request, 'That row is no longer here.')


@staff_member_required
@require_capability('b2b.write')
def pricelist_detail(request, pricelist_id):
    """Show items on a price list + form to add / edit / delete rows."""
    from plugins.installed.b2b.models import PriceList  # noqa: PLC0415
    from plugins.installed.crm.models import Account  # noqa: PLC0415
    from plugins.registry import app_registry  # noqa: PLC0415

    pricelist = get_object_or_404(PriceList, pk=pricelist_id)

    if request.method == 'POST':
        _handle_post(request, pricelist)
        return HttpResponseRedirect(request.path)

    items = list(pricelist.items.select_related('product', 'variant').order_by('product__name'))

    plugin = app_registry.get('b2b')
    return render(
        request,
        'b2b/dashboard/pricelist_detail.html',
        {
            'pricelist': pricelist,
            'items': items,
            'companies': list(pricelist.accounts.prefetch_related('customers')),
            'known_companies': Account.objects.order_by('name').values_list('name', flat=True)[
                :500
            ],
            'lists_off': plugin.get_config_value('price_lists', 'off') == 'off',
            'active_nav': 'b2b',
            'breadcrumb_trail': _trail(
                {'label': 'Price lists', 'url': '/dashboard/apps/b2b/pricelists/'},
                {'label': pricelist.name},
            ),
        },
    )
