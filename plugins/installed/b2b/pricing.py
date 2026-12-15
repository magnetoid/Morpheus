"""What a company's price list makes a product cost for its people.

Answers ``PRODUCT_CALCULATE_PRICE`` after every other rule (``B2bPlugin.ready``), so
an agreed price is the last word on what a page shows and on what the cart charges.
"""

from __future__ import annotations

from decimal import Decimal

#: Where one request's customer keeps the rows already read, so a shelf of products
#: asks for the lists once and for each product's rows once.
_MEMO = '_b2b_price_rows'


def _list_ids(customer) -> list:
    """The price lists that apply to ``customer``'s companies. A company with no
    list of its own takes the default one; a person with no company takes none."""
    from plugins.installed.b2b.models import PriceList
    from plugins.installed.crm.models import Account

    companies = set(Account.objects.filter(customers=customer.pk).values_list('pk', flat=True))
    if not companies:
        return []
    links = PriceList.accounts.through.objects.filter(account_id__in=companies).values_list(
        'pricelist_id', 'account_id'
    )
    lists, served = set(), set()
    for list_id, company in links:
        lists.add(list_id)
        served.add(company)
    if companies - served:
        lists.update(PriceList.objects.filter(is_default=True).values_list('pk', flat=True))
    return list(lists)


def _rows(customer, product) -> list:
    """``(list, edition or None, amount, currency)`` of this product in those lists."""
    from plugins.installed.b2b.models import PriceListItem

    memo = getattr(customer, _MEMO, None)
    if memo is None:
        memo = {'lists': _list_ids(customer), 'rows': {}}
        setattr(customer, _MEMO, memo)
    if not memo['lists']:
        return []
    if product.pk not in memo['rows']:
        memo['rows'][product.pk] = list(
            PriceListItem.objects.filter(
                price_list__in=memo['lists'], product=product.pk, price__gt=Decimal('0')
            ).values_list('price_list_id', 'variant_id', 'price', 'price_currency')
        )
    return memo['rows'][product.pk]


def list_amount(customer, product, variant, currency: str) -> Decimal | None:
    """The agreed amount in ``currency``, or None when no list names one.

    In each list an edition's own row beats the product's; between lists the lowest
    wins. A row in another currency is no price: checkout never converts one.
    """
    if product is None or getattr(customer, 'pk', None) is None:
        return None
    own, whole = {}, {}
    for list_id, edition, stored, code in _rows(customer, product):
        if code != currency:
            continue
        if edition is None:
            prices = whole
        elif variant is not None and edition == variant.pk:
            prices = own
        else:
            continue
        amount = Decimal(getattr(stored, 'amount', stored))
        prices[list_id] = min(prices.get(list_id, amount), amount)
    return min({**whole, **own}.values(), default=None)


def apply(value, *, product, customer, variant, mode: str):
    """``value`` with the customer's list price applied as ``mode`` says."""
    from djmoney.money import Money

    # 0 is a copy given away, or a product nothing prices yet: neither is for a list.
    if mode not in ('lowest', 'agreed') or customer is None or not value.amount > 0:
        return value
    currency = str(value.currency)
    amount = list_amount(customer, product, variant, currency)
    if amount is None or (mode == 'lowest' and amount >= value.amount):
        return value
    return Money(amount, currency)
