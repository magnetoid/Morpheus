"""B2B agent tools."""

# ruff: noqa: PLC0415
from __future__ import annotations

from morpheus.core import ToolError, ToolResult, tool


@tool(
    name='b2b.list_quotes',
    description='List recent quotes, optionally filtered by state.',
    scopes=['b2b.read'],
    schema={
        'type': 'object',
        'properties': {
            'state': {
                'type': 'string',
                'enum': [
                    'draft',
                    'sent',
                    'viewed',
                    'accepted',
                    'rejected',
                    'expired',
                    'converted',
                ],
            },
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 25},
        },
    },
)
def list_quotes_tool(*, state: str = '', limit: int = 25) -> ToolResult:
    from plugins.installed.b2b.models import Quote

    qs = Quote.objects.select_related('account', 'contact').order_by('-created_at')
    if state:
        qs = qs.filter(state=state)
    rows = list(qs[: max(1, min(int(limit or 25), 50))])
    return ToolResult(
        output={
            'quotes': [
                {
                    'quote_number': q.quote_number,
                    'state': q.state,
                    'account': q.account.name if q.account_id else '',
                    'total': str(q.total.amount),
                    'created_at': q.created_at.isoformat(),
                }
                for q in rows
            ],
        }
    )


@tool(
    name='b2b.set_net_terms',
    description='Set net-N payment terms for a B2B account.',
    scopes=['b2b.write'],
    schema={
        'type': 'object',
        'properties': {
            'account_name': {'type': 'string'},
            'net_days': {'type': 'integer', 'enum': [15, 30, 45, 60, 90]},
        },
        'required': ['account_name', 'net_days'],
    },
    requires_approval=True,
)
def set_net_terms_tool(*, account_name: str, net_days: int) -> ToolResult:
    from plugins.installed.b2b.models import NetTermsAgreement
    from plugins.installed.crm.models import Account

    try:
        account = Account.objects.get(name__iexact=account_name)
    except Account.DoesNotExist as e:
        raise ToolError(f'Unknown account: {account_name}') from e
    nt, _ = NetTermsAgreement.objects.update_or_create(
        account=account,
        defaults={'net_days': int(net_days), 'is_active': True},
    )
    return ToolResult(
        output={'account': account.name, 'net_days': nt.net_days},
        display=f'Net {nt.net_days} for {account.name}',
    )


def _price_list(name: str):
    from plugins.installed.b2b.models import PriceList

    found = PriceList.objects.filter(name__iexact=(name or '').strip()).first()
    if found is None:
        raise ToolError(f'No price list is called “{name}”. b2b.price_lists names them.')
    return found


@tool(
    name='b2b.price_lists',
    description=(
        'Price lists: the companies on each, the people who buy for them, and the prices. '
        'Says whether the shop uses price lists at all (the b2b setting `price_lists`).'
    ),
    scopes=['b2b.read'],
    schema={
        'type': 'object',
        'properties': {'name': {'type': 'string', 'description': 'One list; blank for all.'}},
    },
)
def price_lists_tool(*, name: str = '') -> ToolResult:
    from plugins.installed.b2b.models import PriceList
    from plugins.registry import app_registry

    lists = [_price_list(name)] if name else list(PriceList.objects.all()[:50])
    plugin = app_registry.get('b2b')
    return ToolResult(
        output={
            'used_in_the_shop': plugin.get_config_value('price_lists', 'off') if plugin else 'off',
            'price_lists': [
                {
                    'name': pl.name,
                    'is_default': pl.is_default,
                    'companies': [
                        {
                            'name': company.name,
                            'people': list(company.customers.values_list('email', flat=True)[:20]),
                        }
                        for company in pl.accounts.all()[:50]
                    ],
                    'price_count': pl.items.count(),
                    'prices': [
                        {
                            'sku': row.variant.sku if row.variant_id else row.product.sku,
                            'product': row.product.name,
                            'edition': row.variant.name if row.variant_id else '',
                            'price': str(row.price.amount),
                            'currency': str(row.price.currency),
                        }
                        for row in pl.items.select_related('product', 'variant').order_by(
                            'product__name'
                        )[:100]
                    ],
                }
                for pl in lists
            ],
        }
    )


@tool(
    name='b2b.set_price',
    description=(
        "Set a product's price on a price list, by SKU: an edition's SKU prices that "
        "edition, a product's own SKU prices every edition. Replaces the price there."
    ),
    scopes=['b2b.write'],
    schema={
        'type': 'object',
        'properties': {
            'price_list': {'type': 'string'},
            'sku': {'type': 'string'},
            'price': {'type': 'string', 'description': 'A number above 0, such as "19.99".'},
        },
        'required': ['price_list', 'sku', 'price'],
    },
    requires_approval=True,
)
def set_price_tool(*, price_list: str, sku: str, price: str) -> ToolResult:
    from core.agents.guardrails import max_price_change_pct
    from plugins.installed.b2b import price_lists

    target = _price_list(price_list)
    try:
        product, edition = price_lists.find_sku(sku)
        amount = price_lists.read_price(price)
        shop = price_lists.shop_price(product, edition)
        cap = max_price_change_pct()
        if cap and shop.amount and abs(amount - shop.amount) / shop.amount * 100 > cap:
            raise ToolError(
                f'{amount} is more than {cap:g}% away from the shop price of {shop.amount}, '
                'the limit in Settings → Agent guardrails.'
            )
        row = price_lists.set_price(target, product, edition, amount)
    except price_lists.PriceListError as e:
        raise ToolError(str(e)) from e
    return ToolResult(
        output={'price_list': target.name, 'sku': sku, 'price': str(row.price)},
        display=f'{product.name}: {row.price} on {target.name}',
    )


@tool(
    name='b2b.set_company',
    description=(
        'Put a company on a price list with the customers who buy for it (by email; each '
        'needs an account in the shop), or take it off with linked=false.'
    ),
    scopes=['b2b.write'],
    schema={
        'type': 'object',
        'properties': {
            'price_list': {'type': 'string'},
            'company': {'type': 'string'},
            'emails': {'type': 'array', 'items': {'type': 'string'}},
            'linked': {'type': 'boolean', 'default': True},
        },
        'required': ['price_list', 'company'],
    },
    requires_approval=True,
)
def set_company_tool(
    *, price_list: str, company: str, emails: list | None = None, linked: bool = True
) -> ToolResult:
    from plugins.installed.b2b import price_lists

    target = _price_list(price_list)
    if not linked:
        found = target.accounts.filter(name__iexact=company.strip()).first()
        if found is None:
            raise ToolError(f'{company} is not on {target.name}.')
        target.accounts.remove(found)
        return ToolResult(
            output={'price_list': target.name, 'company': found.name, 'linked': False},
            display=f'{found.name} is off {target.name}',
        )
    try:
        account, unknown = price_lists.add_company(target, company, emails or [])
    except price_lists.PriceListError as e:
        raise ToolError(str(e)) from e
    return ToolResult(
        output={
            'price_list': target.name,
            'company': account.name,
            'linked': True,
            'no_account_under': unknown,
        },
        display=f'{account.name} is on {target.name}',
    )
