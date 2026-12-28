"""What the store sold: the one rule every sales report reads.

An order counts once it is placed and not cancelled: paid, its card held, or
placed with a method paid later (cash on delivery, bank transfer). An order
left unpaid at the payment step, a cancelled one and one whose card hold was
given back do not count. A paid order counts whatever its status says: Stripe's
webhook left paid orders 'pending' until it was fixed, so older ones still are. Its sales are its total minus the refunds processed
on it, whenever they were made, so a period's figure says what its orders
brought in after their returns.

Until v0.157.0 each report had its own rule: the home tiles, the Sales page,
Linda's summaries and the cohorts counted every order, cancelled and unpaid
ones too, or statuses no order ever has ('paid', 'completed').
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from django.db.models import Count, Max, Q, Sum

from plugins.installed.orders.services import PAID_STATUSES

#: The order statuses that count as a sale. 'refunded' counts, at nothing once
#: its refunds are netted, so the order is still one the store took.
SALE_STATUSES = (*PAID_STATUSES, 'refunded')
#: Payment states that say the money was taken or is held.
_MONEY_TAKEN = ('paid', 'authorized', 'partially_refunded', 'refunded')

_ZERO = Decimal('0.00')


@dataclass
class Sales:
    """A period's counted orders and what they brought in, in one currency."""

    orders: int = 0
    gross: Decimal = _ZERO
    refunds: Decimal = _ZERO
    net: Decimal = _ZERO
    currency: str = ''
    #: Net sales in any other currency, which the figures above leave out.
    others: dict = field(default_factory=dict)


def counted(qs=None):
    """The orders in ``qs`` (default: all) that count as sales."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    qs = Order.objects.all() if qs is None else qs
    return (
        qs.filter(
            Q(status__in=SALE_STATUSES)
            | (Q(payment_status__in=_MONEY_TAKEN) & ~Q(status='cancelled'))
        )
        .exclude(payment_status='released')
        # A free exchange order (C4) sends a replacement: nothing was bought.
        .exclude(source='exchange', total=0)
    )


def _refunds_by(orders, *keys):
    from plugins.installed.orders.models import Refund  # noqa: PLC0415

    return (
        Refund.objects.filter(order__in=orders.values('pk'), is_processed=True)
        .values(*keys)
        .annotate(s=Sum('amount'))
    )


def net_sales(qs=None) -> Sales:
    """Counted orders in ``qs``, their totals and refunds, per currency.

    The figures are in the currency most of the orders carry; amounts in any
    other currency are in ``others`` and never added to them.
    """
    orders = counted(qs)
    per = {
        row['total_currency']: (row['n'], Decimal(str(row['t'] or 0)))
        for row in orders.values('total_currency').annotate(n=Count('id'), t=Sum('total'))
    }
    if not per:
        return Sales()
    refunds: dict = defaultdict(Decimal)
    for row in _refunds_by(orders, 'order__total_currency'):
        refunds[row['order__total_currency']] += Decimal(str(row['s'] or 0))
    currency = Counter({code: n for code, (n, _) in per.items()}).most_common(1)[0][0]
    n, gross = per[currency]
    refunded = refunds[currency]
    return Sales(
        orders=n,
        gross=gross.quantize(_ZERO),
        refunds=refunded.quantize(_ZERO),
        net=(gross - refunded).quantize(_ZERO),
        currency=str(currency),
        others={
            str(code): (total - refunds[code]).quantize(_ZERO)
            for code, (_, total) in per.items()
            if code != currency
        },
    )


def _sold_lines(qs, by: str):
    """The lines that say what sold. By revenue one that cost nothing says nothing; by
    units a free download counts, and only what a promotion gave away does not."""
    from plugins.installed.orders.models import OrderItem  # noqa: PLC0415

    lines = OrderItem.objects.filter(order__in=counted(qs).values('pk'))
    if by != 'units':
        return lines.filter(total_price__gt=0)
    return lines.exclude(pk__in=_gift_lines(lines))


def _gift_lines(lines) -> list:
    """The ids of the lines a promotion gave. An order names its gifts by product, so one
    free line of that product is taken for each; what the buyer chose for nothing stays."""
    free = lines.filter(total_price=0, order__metadata__gift_lines__isnull=False)
    left: dict = {}
    found = []
    for pk, order, product, metadata in free.values_list(
        'pk', 'order_id', 'product_id', 'order__metadata'
    ):
        if order not in left:
            left[order] = Counter(str(g.get('product_id') or '') for g in metadata['gift_lines'])
        if left[order][str(product)] > 0:
            left[order][str(product)] -= 1
            found.append(pk)
    return found


def sold_currencies(qs=None, *, by: str = 'revenue') -> list[str]:
    """The currencies of the lines ``best_sellers`` ranks, the commonest first: it lists
    the first one's products, and whoever shows the list names the others."""
    return list(
        _sold_lines(qs, by)
        .order_by()
        .values('total_price_currency')
        .annotate(n=Count('id'))
        .order_by('-n', 'total_price_currency')
        .values_list('total_price_currency', flat=True)
    )


def best_sellers(qs=None, *, limit: int = 5, by: str = 'revenue') -> list[dict]:
    """The products the counted orders in ``qs`` sold most of, by what their lines came
    to (``by='units'``: by units): ``[{product_id, name, units, revenue, currency}]``.
    A line's price is before the order's discounts and refunds, since neither names a
    product. A product renamed since is one row, under its name today; one deleted since
    is told apart by its name. Only the currency most lines carry."""
    from django.db.models import Case, F, Max, Value, When  # noqa: PLC0415
    from django.db.models.functions import Coalesce  # noqa: PLC0415

    currency = next(iter(sold_currencies(qs, by=by)), None)
    if not currency:
        return []
    lines = _sold_lines(qs, by)
    rows = (
        lines.filter(total_price_currency=currency)
        .annotate(gone=Case(When(product__isnull=True, then=F('product_name')), default=Value('')))
        .order_by()
        .values('product_id', 'gone')
        .annotate(
            name=Coalesce(Max('product__name'), Max('product_name')),
            units=Sum('quantity'),
            revenue=Sum('total_price'),
        )
        .order_by('-units' if by == 'units' else '-revenue', 'name')[:limit]
    )
    return [
        {
            'product_id': row['product_id'],
            'name': row['name'] or '',
            'units': int(row['units'] or 0),
            'revenue': Decimal(str(row['revenue'] or 0)).quantize(_ZERO),
            'currency': str(currency),
        }
        for row in rows
    ]


def net_by_order(order_ids, *, currency: str = '') -> dict[str, Decimal]:
    """Net sales of each listed order that counts, keyed by its id as text;
    only the orders in ``currency`` when one is given."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    orders = counted(Order.objects.filter(pk__in=list(order_ids)))
    if currency:
        orders = orders.filter(total_currency=currency)
    out = {str(pk): Decimal(str(total or 0)) for pk, total in orders.values_list('pk', 'total')}
    for row in _refunds_by(orders, 'order_id'):
        key = str(row['order_id'])
        if key in out:
            out[key] -= Decimal(str(row['s'] or 0))
    return {key: value.quantize(_ZERO) for key, value in out.items()}


def net_by_day(qs, tz) -> dict[date, tuple[int, Decimal]]:
    """``{day: (orders, net)}`` for the counted orders in ``qs``, by the day
    each was placed on the ``tz`` clock, in :func:`net_sales`' currency."""
    from django.db.models.functions import TruncDate  # noqa: PLC0415

    from plugins.installed.orders.models import Refund  # noqa: PLC0415

    currency = net_sales(qs).currency
    orders = counted(qs).filter(total_currency=currency)
    # Added up by the database, a row a day: the home page draws any window the
    # merchant picks, "all time" too, and this used to read every order of it.
    out: dict = {
        row['day']: (row['n'], Decimal(str(row['s'] or 0)))
        for row in orders.annotate(day=TruncDate('placed_at', tzinfo=tz))
        .values('day')
        .annotate(n=Count('pk'), s=Sum('total'))
        .order_by()
        if row['day'] is not None
    }
    # A refund comes off the day its order was placed, as net_by_order has it.
    refunded = (
        Refund.objects.filter(order__in=orders.values('pk'), is_processed=True)
        .annotate(day=TruncDate('order__placed_at', tzinfo=tz))
        .values('day')
        .annotate(s=Sum('amount'))
        .order_by()
    )
    for row in refunded:
        if row['day'] in out:
            n, total = out[row['day']]
            out[row['day']] = (n, total - Decimal(str(row['s'] or 0)))
    return {day: (n, total.quantize(_ZERO)) for day, (n, total) in out.items()}


@dataclass
class CustomerSales:
    """What one customer bought: their counted orders and net sales, in the
    currency most of their orders carry, and when they last ordered."""

    orders: int
    net: Decimal
    currency: str
    last_order_at: datetime | None


def by_customer(customer_ids=None) -> dict[str, CustomerSales]:
    """``{customer pk as text: CustomerSales}`` for the listed customers (default:
    every customer with an order that counts). A customer with none is absent."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    qs = Order.objects.filter(customer__isnull=False)
    if customer_ids is not None:
        qs = qs.filter(customer_id__in=list(customer_ids))
    orders = counted(qs)
    refunds = {
        (row['order__customer_id'], row['order__total_currency']): Decimal(str(row['s'] or 0))
        for row in _refunds_by(orders, 'order__customer_id', 'order__total_currency')
    }
    best: dict = {}
    last: dict = {}
    for row in orders.values('customer_id', 'total_currency').annotate(
        n=Count('id'), t=Sum('total'), last=Max('placed_at')
    ):
        key = str(row['customer_id'])
        if row['last'] is not None and (key not in last or row['last'] > last[key]):
            last[key] = row['last']
        kept = best.get(key)
        if kept is None or (row['n'], str(row['total_currency'])) > (
            kept['n'],
            str(kept['total_currency']),
        ):
            best[key] = row
    return {
        key: CustomerSales(
            orders=row['n'],
            net=(
                Decimal(str(row['t'] or 0))
                - refunds.get((row['customer_id'], row['total_currency']), _ZERO)
            ).quantize(_ZERO),
            currency=str(row['total_currency']),
            last_order_at=last.get(key),
        )
        for key, row in best.items()
    }
