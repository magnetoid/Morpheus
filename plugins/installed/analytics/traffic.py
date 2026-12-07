"""The Traffic page's report (v0.206.0): the period against the one before it, day by day
(by the hour for today), the pages people read, and who came back."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db.models import Count, Exists, Max, OuterRef, Q, Sum
from django.utils import timezone
from djmoney.money import Money

from core.utils.site import store_timezone, store_today
from plugins.installed.analytics import charts
from plugins.installed.analytics.services import day_bounds
from plugins.installed.analytics.visits import _path, _pct

#: What the chart can draw.
METRICS = {
    'visits': 'Visits',
    'visitors': 'Visitors',
    'pageviews': 'Pageviews',
    'sales': 'Sales',
}
#: The daily rollup each of them is kept under ('sessions' is visits).
_ROLLED = {'visits': 'sessions', 'visitors': 'visitors', 'pageviews': 'pageviews'}


def _change(now, before) -> int | None:
    """The change in per cent, or None when there was nothing before to compare with."""
    return round(float(now - before) / float(before) * 100) if before else None


def _rolled(metric: str, first: date, last: date) -> dict[date, int]:
    from plugins.installed.analytics.models import DailyMetric  # noqa: PLC0415

    rows = DailyMetric.objects.filter(
        metric=_ROLLED[metric], dimension='', day__gte=first, day__lte=last
    )
    return dict(rows.values_list('day').annotate(n=Sum('value_int')))


def _orders(first: date, last: date):
    from plugins.installed.orders.models import Order  # noqa: PLC0415

    return Order.objects.filter(
        placed_at__gte=day_bounds(first)[0], placed_at__lt=day_bounds(last)[1]
    )


def _sales_by(first: date, last: date, currency: str, key) -> dict:
    """Net sales grouped by ``key(when the order was placed, on the store's clock)``."""
    from plugins.installed.orders.reports import counted, net_by_order  # noqa: PLC0415

    orders = counted(_orders(first, last)).filter(total_currency=currency)
    nets = net_by_order(orders.values_list('pk', flat=True))
    out: dict = defaultdict(Decimal)
    for pk, placed_at in orders.values_list('pk', 'placed_at'):
        out[key(timezone.localtime(placed_at, store_timezone()))] += nets.get(str(pk), Decimal('0'))
    return out


def _by_day(metric: str, first: date, last: date, currency: str) -> list:
    if metric == 'sales':
        found = _sales_by(first, last, currency, datetime.date)
    else:
        found = _rolled(metric, first, last)
    return [found.get(first + timedelta(days=i), 0) for i in range((last - first).days + 1)]


def _by_hour(metric: str, day: date, currency: str) -> list:
    from plugins.installed.analytics.models import AnalyticsEvent, AnalyticsVisit  # noqa: PLC0415

    if metric == 'sales':
        found = _sales_by(day, day, currency, lambda at: at.hour)
        return [found.get(hour, 0) for hour in range(24)]
    if metric == 'pageviews':
        start, end = day_bounds(day)
        rows = AnalyticsEvent.objects.filter(
            name='pageview', created_at__gte=start, created_at__lt=end
        ).values_list('created_at', 'pk')
    else:
        key = 'visitor' if metric == 'visitors' else 'pk'
        rows = AnalyticsVisit.objects.filter(day=day).values_list('started_at', key)
    hours: list[set] = [set() for _ in range(24)]
    for at, who in rows:
        hours[timezone.localtime(at, store_timezone()).hour].add(who)
    return [len(found) for found in hours]


def _series(metric: str, days: int, first: date, today: date, currency: str) -> list[dict]:
    if days == 1:
        yesterday = today - timedelta(days=1)
        now, before = (_by_hour(metric, day, currency) for day in (today, yesterday))
        labels = [f'{hour:02d}:00' for hour in range(24)]
        earlier = [f'yesterday {label}' for label in labels]
    else:
        start = first - timedelta(days=days)
        now = _by_day(metric, first, today, currency)
        before = _by_day(metric, start, first - timedelta(days=1), currency)
        labels = [f'{first + timedelta(days=i):%b %-d}' for i in range(days)]
        earlier = [f'{start + timedelta(days=i):%b %-d}' for i in range(days)]
    return [
        {'label': label, 'value': v, 'before_label': before_label, 'before': b}
        for label, v, before_label, b in zip(labels, now, earlier, before, strict=True)
    ]


def _visit_totals(first: date, last: date) -> dict:
    from plugins.installed.analytics.models import AnalyticsVisit  # noqa: PLC0415

    return AnalyticsVisit.objects.filter(day__gte=first, day__lte=last).aggregate(
        visits=Count('id'),
        visitors=Count('visitor', distinct=True),
        converted=Count('id', filter=Q(purchases__gt=0)),
        one_page=Count('id', filter=Q(pageviews=1)),
    )


def _people(first: date, today: date, totals: dict) -> dict:
    """New and returning visitors: returning is one counted on an earlier day than the
    period's first. A visitor counted without cookies has a new key every day, so is new."""
    from plugins.installed.analytics.models import AnalyticsVisit  # noqa: PLC0415

    earlier = AnalyticsVisit.objects.filter(visitor=OuterRef('visitor'), day__lt=first)
    returning = (
        AnalyticsVisit.objects.filter(day__gte=first, day__lte=today)
        .filter(Exists(earlier))
        .values('visitor')
        .distinct()
        .count()
    )
    return {
        'new': totals['visitors'] - returning,
        'returning': returning,
        'returning_share': _pct(returning, totals['visitors']),
        'one_page': _pct(totals['one_page'], totals['visits']),
    }


def traffic_report(*, days: int = 30, metric: str = 'visits') -> dict:
    """Today and the ``days - 1`` days before it, on the store's clock."""
    from plugins.dropshipping.importer import store_currency  # noqa: PLC0415
    from plugins.installed.orders.reports import net_sales  # noqa: PLC0415

    days = max(1, min(int(days or 30), 365))
    metric = metric if metric in METRICS else 'visits'
    today = store_today()
    first = today - timedelta(days=days - 1)
    spans = ((first, today), (first - timedelta(days=days), first - timedelta(days=1)))
    sold = [net_sales(_orders(*span)) for span in spans]
    currency = sold[0].currency or sold[1].currency or store_currency()
    # A period sold in another currency is no basis for a comparison.
    nets = [s.net if s.orders and s.currency == currency else Decimal('0') for s in sold]
    visits = [_visit_totals(*span) for span in spans]
    pairs = [
        ('visits', 'Visits', [sum(_rolled('visits', *span).values()) for span in spans]),
        ('visitors', 'Visitors', [v['visitors'] for v in visits]),
        ('pageviews', 'Pageviews', [sum(_rolled('pageviews', *span).values()) for span in spans]),
        ('orders', 'Orders', [s.orders for s in sold]),
        ('conversion', 'Conversion', [_pct(v['converted'], v['visits']) for v in visits]),
        ('sales', 'Sales', nets),
    ]
    return {
        'days': days,
        'metric': metric,
        'metric_label': METRICS[metric],
        'currency': currency,
        'totals': [
            {
                'key': key,
                'label': label,
                'value': now,
                'before': before,
                'change': _change(now, before),
                'text': _text(key, currency)(now),
            }
            for key, label, (now, before) in pairs
        ],
        'series': _series(metric, days, first, today, currency),
        'people': _people(first, today, visits[0]),
    }


def _text(metric: str, currency: str):
    """How a value of ``metric`` is written."""
    if metric == 'sales':
        from core.templatetags.morph import money_filter  # noqa: PLC0415

        return lambda value: str(money_filter(Money(value, currency)))
    if metric == 'conversion':
        return lambda value: f'{value}%'
    return lambda value: f'{round(value):,}'


def chart_for(report: dict) -> dict | None:
    return charts.line_chart(report['series'], _text(report['metric'], report['currency']))


def top_pages(*, days: int = 30, limit: int = 10) -> list[dict]:
    """The most viewed pages, with the average time in view (seconds) and scroll (per cent)
    of the readings that reported them, else None. Read from the raw events, so it reaches
    back as far as the store keeps those."""
    from plugins.installed.analytics.models import AnalyticsEvent  # noqa: PLC0415

    first = store_today() - timedelta(days=max(1, int(days)) - 1)
    recent = AnalyticsEvent.objects.filter(created_at__gte=day_bounds(first)[0]).order_by()
    views: dict[str, int] = defaultdict(int)
    for url, n in recent.filter(name='pageview').values_list('url').annotate(n=Count('id')):
        if _path(url):
            views[_path(url)] += n
    ranked = sorted(views.items(), key=lambda row: (-row[1], row[0]))[:limit]
    read: dict[str, list] = {path: [] for path, _ in ranked}
    # One reading can report several times (`pid`), its time adding up. An event without
    # one is from the script before v0.206.0, which counted a hidden tab's time too.
    for row in (
        recent.filter(name='page.leave', payload__pid__isnull=False)
        .values('url', 'payload__pid')
        .annotate(ms=Max('duration_ms'), scroll=Max('scroll_depth'))
    ):
        if _path(row['url']) in read:
            read[_path(row['url'])].append((row['ms'] or 0, row['scroll'] or 0))
    out = []
    for path, n in ranked:
        times = read[path]
        seconds = round(sum(ms for ms, _ in times) / len(times) / 1000) if times else None
        out.append(
            {
                'path': path,
                'views': n,
                'seconds': seconds,
                'time': '' if seconds is None else f'{seconds // 60}:{seconds % 60:02d}',
                'scroll': round(sum(s for _, s in times) / len(times)) if times else None,
            }
        )
    return out


def named_products(rows: list[dict]) -> list[dict]:
    """``top_products`` rows with each product's name; its address when it is gone."""
    from plugins.installed.catalog.models import Product  # noqa: PLC0415

    names = dict(
        Product.objects.filter(slug__in=[r['product_slug'] for r in rows]).values_list(
            'slug', 'name'
        )
    )
    return [{**row, 'name': names.get(row['product_slug'], row['product_slug'])} for row in rows]
