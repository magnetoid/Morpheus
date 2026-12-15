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
    from plugins.installed.b2b import quotes
    from plugins.installed.b2b.models import Quote

    qs = Quote.objects.select_related('account', 'contact').order_by('-created_at')
    if state:
        qs = qs.filter(state=state)
    quotes.expire_due()
    rows = list(qs[: max(1, min(int(limit or 25), 50))])
    return ToolResult(
        output={
            'quotes': [
                {
                    'quote_number': q.quote_number,
                    'state': q.state,
                    'account': q.account.name if q.account_id else '',
                    'email': q.contact_email,
                    'open_until': q.valid_until.isoformat() if q.valid_until else '',
                    'total': str(q.total.amount),
                    'created_at': q.created_at.isoformat(),
                }
                for q in rows
            ],
        }
    )


@tool(
    name='b2b.save_quote',
    description=(
        'Write a quote for a customer as a draft, or change a draft by its quote_number. '
        '`lines` replaces every line. A line without a price costs what this customer pays '
        'in the shop. Nothing reaches the customer until b2b.send_quote.'
    ),
    scopes=['b2b.write'],
    schema={
        'type': 'object',
        'properties': {
            'quote_number': {'type': 'string', 'description': 'A draft to change; blank: new.'},
            'email': {'type': 'string'},
            'company': {'type': 'string'},
            'country': {'type': 'string', 'description': 'Where it goes, such as "DE".'},
            'state': {'type': 'string'},
            'shipping': {'type': 'string', 'description': 'An amount, such as "12.50".'},
            'discount': {'type': 'string', 'description': 'An amount off the lines.'},
            'valid_until': {'type': 'string', 'description': 'YYYY-MM-DD'},
            'note': {'type': 'string', 'description': 'Shown to the customer.'},
            'lines': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {
                        'sku': {'type': 'string'},
                        'description': {'type': 'string'},
                        'price': {'type': 'string'},
                        'quantity': {'type': 'integer', 'minimum': 1},
                    },
                },
            },
        },
    },
)
def save_quote_tool(
    *, quote_number: str = '', company: str = '', lines: list | None = None, **fields
) -> ToolResult:
    from django.db import transaction

    from plugins.installed.b2b import companies, quotes

    allowed = ('email', 'country', 'state', 'shipping', 'discount', 'valid_until', 'note')
    changes = {key: fields[key] for key in allowed if fields.get(key) is not None}
    try:
        with transaction.atomic():
            quote = _quote(quote_number) if quote_number else quotes.create_quote()
            discount = quote.discount_total.amount
            if company:
                changes['account'] = companies.save_company(company)[0]
            if lines is not None:
                for old in list(quote.lines.values_list('pk', flat=True)):
                    quote = quotes.remove_line(quote, old)
                # A line without a price costs what this customer pays.
                who = {k: changes.pop(k) for k in ('account', 'email') if k in changes}
                changes.setdefault('discount', discount)
                quote = quotes.update(quote, **who)
                for line in lines:
                    _check_price(line)
                    quote = quotes.add_line(
                        quote,
                        sku=line.get('sku', ''),
                        description=line.get('description', ''),
                        price=line.get('price'),
                        quantity=line.get('quantity', 1),
                    )
            quote = quotes.update(quote, **changes)
    except (quotes.QuoteError, companies.CompanyError) as e:
        raise ToolError(str(e)) from e
    return ToolResult(
        output={
            'quote_number': quote.quote_number,
            'state': quote.state,
            'total': str(quote.total),
            'tax': str(quote.tax_total),
            'page': f'/dashboard/b2b/quotes/{quote.pk}/',
        },
        display=f'{quote.quote_number}: {quote.total}',
    )


def _quote(number: str):
    from plugins.installed.b2b.models import Quote

    found = Quote.objects.filter(quote_number__iexact=(number or '').strip()).first()
    if found is None:
        raise ToolError(f'No quote has the number {number}. b2b.list_quotes names them.')
    return found


def _check_price(line: dict) -> None:
    """The agents' price limit, for a line that names a product and a price."""
    from plugins.installed.b2b import price_lists

    if not line.get('sku') or line.get('price') in (None, ''):
        return
    try:
        product, edition = price_lists.find_sku(line['sku'])
        amount = price_lists.read_price(line['price'])
    except price_lists.PriceListError as e:
        raise ToolError(str(e)) from e
    _within_cap(amount, price_lists.shop_price(product, edition))


def _within_cap(amount, shop) -> None:
    from core.agents.guardrails import max_price_change_pct

    cap = max_price_change_pct()
    if cap and shop.amount and abs(amount - shop.amount) / shop.amount * 100 > cap:
        raise ToolError(
            f'{amount} is more than {cap:g}% away from the shop price of {shop.amount}, '
            'the limit in Settings → Agent guardrails.'
        )


@tool(
    name='b2b.send_quote',
    description=(
        'Email a quote to its customer, who can then accept it as an order. With '
        "reopen=true, take a sent quote back to a draft instead: the customer's link stops "
        'working until it is sent again.'
    ),
    scopes=['b2b.write'],
    schema={
        'type': 'object',
        'properties': {
            'quote_number': {'type': 'string'},
            'reopen': {'type': 'boolean', 'default': False},
        },
        'required': ['quote_number'],
    },
    requires_approval=True,
)
def send_quote_tool(*, quote_number: str, reopen: bool = False) -> ToolResult:
    from plugins.installed.b2b import quotes

    quote = _quote(quote_number)
    try:
        quote = quotes.reopen(quote) if reopen else quotes.send(quote)
    except quotes.QuoteError as e:
        raise ToolError(str(e)) from e
    return ToolResult(
        output={
            'quote_number': quote.quote_number,
            'state': quote.state,
            'emailed_to': '' if reopen else quote.contact_email,
            'open_until': quote.valid_until.isoformat() if quote.valid_until else '',
        },
        display=f'{quote.quote_number} reopened'
        if reopen
        else f'{quote.quote_number} sent to {quote.contact_email}',
    )


@tool(
    name='b2b.companies',
    description=(
        'Companies: who buys for each, its price lists, its payment terms, what it owes and '
        'which orders are overdue. Says whether paying later is switched on.'
    ),
    scopes=['b2b.read'],
    schema={
        'type': 'object',
        'properties': {'name': {'type': 'string', 'description': 'One company; blank for all.'}},
    },
)
def companies_tool(*, name: str = '') -> ToolResult:
    from django.utils import timezone

    from core.pricing import store_currency
    from plugins.installed.b2b import companies, net_terms
    from plugins.installed.b2b.models import NetTermsAgreement
    from plugins.installed.crm.models import Account

    if name:
        found = companies.find(name)
        if found is None:
            raise ToolError(f'No company is called “{name}”.')
        rows = [found]
    else:
        rows = list(Account.objects.order_by('name')[:50])
    today = timezone.localdate()
    out = []
    for company in rows:
        terms = NetTermsAgreement.objects.filter(account=company).first()
        limit = terms.credit_limit if terms else None
        currency = str(limit.currency) if limit is not None else store_currency()
        out.append(
            {
                'name': company.name,
                'people': list(company.customers.values_list('email', flat=True)[:50]),
                'price_lists': list(company.price_lists.values_list('name', flat=True)),
                'terms': {
                    'net_days': terms.net_days,
                    'credit_limit': str(limit.amount) if limit is not None else 'none',
                    'active': terms.is_active,
                }
                if terms
                else None,
                'owes': str(net_terms.owed(company, currency)),
                'currency': currency,
                'overdue_orders': [
                    o.order_number
                    for o in net_terms.unpaid_orders(company)
                    if (net_terms.due_date(o) or today) < today
                ][:50],
            }
        )
    return ToolResult(output={'paying_later_is_on': net_terms.enabled(), 'companies': out})


@tool(
    name='b2b.set_net_terms',
    description=(
        "Set a company's payment terms: how many days it has to pay and its credit limit. "
        'active=false stops it ordering on account.'
    ),
    scopes=['b2b.write'],
    schema={
        'type': 'object',
        'properties': {
            'account_name': {'type': 'string'},
            'net_days': {'type': 'integer', 'enum': [15, 30, 45, 60, 90]},
            'credit_limit': {
                'type': 'string',
                'description': 'In the store currency; "none" for no limit. Left out: as it is.',
            },
            'active': {'type': 'boolean', 'default': True},
        },
        'required': ['account_name', 'net_days'],
    },
    requires_approval=True,
)
def set_net_terms_tool(
    *, account_name: str, net_days: int, credit_limit: str = '', active: bool = True
) -> ToolResult:
    from plugins.installed.b2b import companies, net_terms
    from plugins.installed.b2b.models import NetTermsAgreement
    from plugins.installed.b2b.quotes import QuoteError, read_amount

    account = companies.find(account_name)
    if account is None:
        raise ToolError(f'Unknown account: {account_name}')
    asked = str(credit_limit or '').strip().lower()
    try:
        if asked == 'none':
            limit = None
        elif asked:
            limit = read_amount(asked, 'credit limit')
        else:
            present = NetTermsAgreement.objects.filter(account=account).first()
            if present is None:
                raise ToolError('Say the credit limit: an amount, or "none" for no limit.')
            limit = present.credit_limit.amount if present.credit_limit is not None else None
        terms = net_terms.set_terms(account, days=int(net_days), limit=limit, active=active)
    except (net_terms.TermsError, QuoteError) as e:
        raise ToolError(str(e)) from e
    return ToolResult(
        output={
            'account': account.name,
            'net_days': terms.net_days,
            'credit_limit': 'none' if limit is None else str(limit),
            'active': terms.is_active,
        },
        display=f'Net {terms.net_days} for {account.name}',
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
    from plugins.installed.b2b import price_lists

    target = _price_list(price_list)
    try:
        product, edition = price_lists.find_sku(sku)
        amount = price_lists.read_price(price)
        shop = price_lists.shop_price(product, edition)
        _within_cap(amount, shop)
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
        'Make a company, or change who buys for it (by email; each needs an account in the '
        'shop). With price_list, also put it on that list, or take it off with linked=false.'
    ),
    scopes=['b2b.write'],
    schema={
        'type': 'object',
        'properties': {
            'company': {'type': 'string'},
            'emails': {'type': 'array', 'items': {'type': 'string'}},
            'remove_emails': {'type': 'array', 'items': {'type': 'string'}},
            'price_list': {'type': 'string'},
            'linked': {'type': 'boolean', 'default': True},
        },
        'required': ['company'],
    },
    requires_approval=True,
)
def set_company_tool(
    *,
    company: str,
    emails: list | None = None,
    remove_emails: list | None = None,
    price_list: str = '',
    linked: bool = True,
) -> ToolResult:
    from plugins.installed.b2b import companies

    target = _price_list(price_list) if price_list else None
    if target is not None and not linked:
        found = target.accounts.filter(name__iexact=company.strip()).first()
        if found is None:
            raise ToolError(f'{company} is not on {target.name}.')
        target.accounts.remove(found)
        return ToolResult(
            output={'price_list': target.name, 'company': found.name, 'linked': False},
            display=f'{found.name} is off {target.name}',
        )
    try:
        account, unknown = companies.save_company(company, emails or [])
    except companies.CompanyError as e:
        raise ToolError(str(e)) from e
    if remove_emails:
        companies.remove_people(account, remove_emails)
    if target is not None:
        target.accounts.add(account)
    return ToolResult(
        output={
            'company': account.name,
            'people': list(account.customers.values_list('email', flat=True)[:50]),
            'price_list': target.name if target else '',
            'linked': target is not None,
            'no_account_under': unknown,
        },
        display=f'{account.name} is on {target.name}' if target else f'{account.name} saved',
    )
