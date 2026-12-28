"""Dashboard-home contributions from the orders plugin.

Subscribed by ``OrdersPlugin.ready()`` on the ``DASHBOARD_KPIS``,
``DASHBOARD_HOME_PANELS`` and ``DASHBOARD_SETUP_STEPS`` filters
(see core/hooks.py). The KPI dicts are duck-typed stand-ins for the
dashboard's Metric rows — admin_dashboard must stay import-free of
this plugin and vice versa, so the tiny delta/trend helpers are local.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal


def _trend(now, before) -> str:
    if not before:
        return 'flat'
    if now > before:
        return 'up'
    if now < before:
        return 'down'
    return 'flat'


def _pct_delta(now, before) -> str:
    if not before:
        return '—'
    diff = (Decimal(now) - Decimal(before)) / Decimal(before) * Decimal('100')
    sign = '+' if diff >= 0 else ''
    return f'{sign}{diff:.1f}%'


def on_dashboard_kpis(value, date_range=None, **kwargs):
    """Append the sales / orders / average-order KPI tiles (``orders.reports``)."""
    from djmoney.money import Money  # noqa: PLC0415

    from core.templatetags.morph import money_filter  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415
    from plugins.installed.orders.reports import net_sales  # noqa: PLC0415

    sales = net_sales(
        Order.objects.filter(placed_at__gte=date_range.start, placed_at__lt=date_range.end)
    )
    prev = net_sales(
        Order.objects.filter(
            placed_at__gte=date_range.prev_start, placed_at__lt=date_range.prev_end
        )
    )
    revenue, order_count = sales.net, sales.orders
    prev_revenue, prev_count = prev.net, prev.orders
    avg_order = (revenue / order_count) if order_count else Decimal('0')
    prev_avg = (prev_revenue / prev_count) if prev_count else Decimal('0')
    currency = sales.currency or prev.currency or 'USD'
    preset = getattr(date_range, 'preset', '')
    if preset:
        window = f'?preset={preset}'
    elif hasattr(date_range, 'from_str'):
        window = f'?from={date_range.from_str}&to={date_range.to_str}'
    else:
        window = ''

    def shown(amount) -> str:
        return money_filter(Money(amount, currency))

    value.extend(
        [
            {
                'label': 'Total sales',
                'capability': 'orders.read',
                'value': shown(revenue),
                'delta': _pct_delta(revenue, prev_revenue),
                'trend': _trend(revenue, prev_revenue),
                'icon': 'dollar-sign',
                'url': f'/dashboard/analytics/{window}',
                'series': None,
                'hint': 'Orders placed and not cancelled, after their refunds.',
            },
            {
                'label': 'Orders',
                'capability': 'orders.read',
                'value': f'{order_count:,}',
                'delta': _pct_delta(order_count, prev_count),
                'trend': _trend(order_count, prev_count),
                'icon': 'shopping-bag',
                'url': '/dashboard/orders/',
                'series': None,
                'hint': 'Orders placed and not cancelled; unpaid ones left at checkout are not counted.',
            },
            {
                'label': 'Average order',
                'capability': 'orders.read',
                'value': shown(avg_order) if order_count else '—',
                'delta': _pct_delta(avg_order, prev_avg) if order_count else '',
                'trend': _trend(avg_order, prev_avg) if order_count else 'flat',
                'icon': 'trending-up',
                'url': f'/dashboard/analytics/{window}',
                'series': None,
                'hint': 'Average revenue per placed order (Total sales ÷ Orders).',
            },
        ]
    )
    return value


#: A window longer than this many days is drawn by the week, the month, the year.
_BY_DAY, _BY_WEEK, _BY_MONTH = 31, 183, 1100
#: How many labels fit under the bars: a day is two digits, a week is "21 Dec".
_LABELS_BY_DAY, _LABELS_BY_WEEK, _LABELS_OTHERWISE = 16, 7, 12


def _bucket_of(span_days: int):
    """(start of the bucket a day falls in, the bucket after it) for a window that long."""
    if span_days <= _BY_DAY:
        return (lambda d: d), (lambda d: d + timedelta(days=1))
    if span_days <= _BY_WEEK:
        return (lambda d: d - timedelta(days=d.weekday())), (lambda d: d + timedelta(days=7))
    if span_days <= _BY_MONTH:
        return (
            lambda d: d.replace(day=1),
            lambda d: (d.replace(day=28) + timedelta(days=4)).replace(day=1),
        )
    return (lambda d: d.replace(month=1, day=1)), (lambda d: d.replace(year=d.year + 1))


def _bar_names(start, span_days: int) -> tuple[str, str]:
    """(what a bar is called in full, the few characters under it)."""
    from core.i18n.dates import format_day  # noqa: PLC0415

    if span_days <= _BY_DAY:
        return format_day(start), str(start.day)
    if span_days <= _BY_WEEK:
        return f'Week of {format_day(start)}', format_day(start, 'd MMM')
    if span_days <= _BY_MONTH:
        return format_day(start, 'MMMM y'), format_day(start, 'MMM')
    return str(start.year), str(start.year)


def _sales_days(first=None, last=None) -> list[dict]:
    """Net sales from store day ``first`` to ``last`` (the last 14 days when not
    given), oldest first, as the bars the home page draws: a bar a day up to a
    month, then a week, a month or a year each. ``open`` marks the bar today falls
    in, which is not over yet; ``mark`` the bars that carry a label. [] when
    nothing was sold in those days."""
    from datetime import datetime, time  # noqa: PLC0415

    from djmoney.money import Money  # noqa: PLC0415

    from core.templatetags.morph import money_filter  # noqa: PLC0415
    from core.utils.site import store_timezone, store_today  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415
    from plugins.installed.orders.reports import net_by_day, net_sales  # noqa: PLC0415

    tz = store_timezone()
    today = store_today()
    last = min(last or today, today)
    first = first or last - timedelta(days=13)
    placed = Order.objects.filter(
        placed_at__gte=datetime.combine(first, time.min, tzinfo=tz),
        placed_at__lt=datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz),
    )
    by_day = net_by_day(placed, tz)
    if not by_day:
        return []
    span = (last - first).days + 1
    if span > _BY_MONTH:
        # "All time" starts in 2000: draw from the first day that sold. A shorter
        # window keeps its empty days, which are part of what it says.
        first = max(first, min(by_day))
        span = (last - first).days + 1
    start_of, following = _bucket_of(span)
    totals: dict = {}
    for day, (orders, net) in by_day.items():
        n, total = totals.get(start_of(day), (0, Decimal('0')))
        totals[start_of(day)] = (n + orders, total + net)
    starts, cursor = [], start_of(first)
    while cursor <= last:
        starts.append(cursor)
        cursor = following(cursor)
    top = max(totals.get(start, (0, Decimal('0')))[1] for start in starts)
    if top <= 0:
        return []
    currency = net_sales(placed).currency or 'USD'
    if span <= _BY_DAY:
        fit = _LABELS_BY_DAY
    else:
        fit = _LABELS_BY_WEEK if span <= _BY_WEEK else _LABELS_OTHERWISE
    # Past what fits, about eight labels, counted back from the last bar.
    every = -(-len(starts) // min(fit, 8)) if len(starts) > fit else 1
    rows = []
    for i, start in enumerate(starts):
        orders, net = totals.get(start, (0, Decimal('0')))
        label, short = _bar_names(start, span)
        rows.append(
            {
                'label': label,
                'short': short,
                'orders': orders,
                'amount': money_filter(Money(net, currency)),
                'percent': f'{max(net, 0) / top * 100:.1f}',
                'open': start <= today < following(start),
                'mark': (len(starts) - 1 - i) % every == 0,
            }
        )
    return rows


def _recent_orders() -> list:
    """The eight newest orders, each with what was bought in a few words (``contents``)
    and whether it waits to be shipped, which gives its row a Ship button."""
    from plugins.installed.orders.batch import waiting  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    out = []
    newest = Order.objects.select_related('customer', 'channel').order_by('-placed_at')[:8]
    for row in waiting(newest):
        order = row['order']
        order.ready_to_ship = row['ready']
        items = list(order.items.all())
        order.contents = ''
        if items:
            first = items[0]
            many = f'{first.quantity} × ' if first.quantity > 1 else ''
            rest = f' and {len(items) - 1} more' if len(items) > 1 else ''
            order.contents = f'{many}{first.product_name}{rest}'
        out.append(order)
    return out


def _best_sellers(placed) -> list[dict]:
    """The five products that sold most in the chosen days, with their picture and their
    share of the first one's sales (the bar beside each)."""
    from djmoney.money import Money  # noqa: PLC0415

    from core.templatetags.morph import money_filter  # noqa: PLC0415
    from plugins.installed.catalog.models import Product  # noqa: PLC0415
    from plugins.installed.orders.reports import best_sellers  # noqa: PLC0415

    rows = best_sellers(placed, limit=5)
    products = {
        p.pk: p
        for p in Product.objects.filter(
            pk__in=[r['product_id'] for r in rows if r['product_id']]
        ).prefetch_related('images')
    }
    top = rows[0]['revenue'] if rows else None
    return [
        {
            'name': product.name if product else row['name'],
            'url': f'/dashboard/products/{product.pk}/' if product else '',
            'image': product.primary_image if product else None,
            'units': row['units'],
            'amount': money_filter(Money(row['revenue'], row['currency'])),
            'percent': f'{row["revenue"] / top * 100:.1f}',
        }
        for row in rows
        for product in (products.get(row['product_id']),)
    ]


def on_dashboard_panels(value, date_range=None, **kwargs):
    """Fold the newest orders, the chosen days' sales and what sold best in them into
    the home context."""
    from core.utils.site import store_timezone  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    if date_range is not None:
        tz = store_timezone()
        value['sales_days'] = _sales_days(
            date_range.start.astimezone(tz).date(),
            (date_range.end - timedelta(microseconds=1)).astimezone(tz).date(),
        )
        value['best_sellers'] = _best_sellers(
            Order.objects.filter(placed_at__gte=date_range.start, placed_at__lt=date_range.end)
        )
    else:
        value['sales_days'] = _sales_days()

    value['recent_orders'] = _recent_orders()
    return value


def on_setup_steps(value, **kwargs):
    """Append the 'receive a test order' first-run step."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    value.append(
        {
            'key': 'order',
            'label': 'Receive a test order',
            'hint': 'Place an order through the storefront, or use Draft orders.',
            'url': '/dashboard/orders/',
            'done': Order.objects.exists(),
        }
    )
    return value
