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

from django.utils import timezone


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


def _sales_days(days: int = 14) -> list[dict]:
    """Net sales of each of the last ``days`` store days, oldest first, as the bars the
    home page draws; [] when none of them sold anything."""
    from djmoney.money import Money  # noqa: PLC0415

    from core.i18n.dates import format_day  # noqa: PLC0415
    from core.templatetags.morph import money_filter  # noqa: PLC0415
    from core.utils.site import store_timezone, store_today  # noqa: PLC0415
    from plugins.installed.orders.models import Order  # noqa: PLC0415
    from plugins.installed.orders.reports import net_by_day, net_sales  # noqa: PLC0415

    placed = Order.objects.filter(placed_at__gte=timezone.now() - timedelta(days=days + 1))
    by_day = net_by_day(placed, store_timezone())
    today = store_today()
    rows = [
        (day, *by_day.get(day, (0, Decimal('0'))))
        for day in (today - timedelta(days=i) for i in range(days - 1, -1, -1))
    ]
    top = max(net for _, _, net in rows)
    if top <= 0:
        return []
    currency = net_sales(placed).currency or 'USD'
    return [
        {
            'label': format_day(day),
            'short': day.day,
            'orders': orders,
            'amount': money_filter(Money(net, currency)),
            'percent': f'{max(net, 0) / top * 100:.1f}',
        }
        for day, orders, net in rows
    ]


def on_dashboard_panels(value, date_range=None, **kwargs):
    """Fold the newest orders and each day's sales into the home context."""
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    value['sales_days'] = _sales_days()

    value['recent_orders'] = list(
        Order.objects.select_related('customer', 'channel').order_by('-placed_at')[:6]
    )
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
