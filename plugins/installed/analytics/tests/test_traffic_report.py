"""The Traffic page: a daily chart against the period before, what people read and for
how long, and who came back (v0.206.0)."""

from __future__ import annotations

import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, SimpleTestCase, TestCase
from django.utils import timezone

from core.utils.site import store_today
from plugins.installed.analytics import charts, services
from plugins.installed.analytics.agent_tools import analytics_traffic_report_tool
from plugins.installed.analytics.models import (
    AnalyticsEvent,
    AnalyticsSession,
    AnalyticsVisit,
    DailyMetric,
)
from plugins.installed.analytics.traffic import top_pages, traffic_report
from plugins.installed.analytics.visits import replay_visits
from plugins.installed.catalog.models import Product

_BROWSER = (
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 Version/17.5 Safari/605.1.15'
)


def _event(name, minutes_ago=0, *, session=None, **fields):
    event = AnalyticsEvent.objects.create(
        name=name,
        kind='pageview' if name == 'pageview' else fields.pop('kind', 'custom'),
        session=session,
        **fields,
    )
    AnalyticsEvent.objects.filter(pk=event.pk).update(
        created_at=timezone.now() - timedelta(minutes=minutes_ago)
    )
    return event


def _visit(days_ago, visitor, *, pageviews=3, purchases=0):
    day = store_today() - timedelta(days=days_ago)
    start = services.day_bounds(day)[0] + timedelta(hours=10)
    return AnalyticsVisit.objects.create(
        day=day, visitor=visitor, started_at=start, last_seen_at=start,
        channel='direct', pageviews=pageviews, purchases=purchases,
    )  # fmt: skip


def _metric(days_ago, metric, value):
    DailyMetric.objects.create(
        day=store_today() - timedelta(days=days_ago), metric=metric, value_int=value
    )


class LeavingIsNotVisitingTests(TestCase):
    def test_leaving_a_page_never_starts_a_visit(self):
        # A tab left open and closed an hour later was counted as a second visit, of no pages.
        session = AnalyticsSession.objects.create(cookie_id='a')
        _event('pageview', 120, session=session, url='/')
        _event('page.leave', 10, session=session, url='/')
        visits = replay_visits(AnalyticsEvent.objects.all())
        self.assertEqual([v.pageviews for v in visits], [1])

    def test_leaving_within_the_visit_extends_it(self):
        session = AnalyticsSession.objects.create(cookie_id='a')
        _event('pageview', 20, session=session, url='/')
        left = _event('page.leave', 5, session=session, url='/')
        left.refresh_from_db()
        (visit,) = replay_visits(AnalyticsEvent.objects.all())
        self.assertEqual(visit.last_seen_at, left.created_at)


class BeaconLimitsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_time_and_scroll_are_kept_within_reason(self):
        Client(HTTP_USER_AGENT=_BROWSER).post(
            '/api/analytics/track/',
            data=json.dumps(
                {'name': 'page.leave', 'url': '/', 'duration_ms': 10**12, 'scroll_depth': -5}
            ),
            content_type='application/json',
        )
        event = AnalyticsEvent.objects.get(name='page.leave')
        self.assertEqual((event.duration_ms, event.scroll_depth), (30 * 60 * 1000, 0))


class TopPagesTests(TestCase):
    def test_views_time_and_scroll_per_page(self):
        for url in ('/books/', '/books/?utm_source=x', '/about/'):
            _event('pageview', 1, url=url)
        # One reading of the page reports twice (the tab was hidden, then closed): the last counts.
        for ms, scroll in ((10_000, 20), (40_000, 80)):
            _event('page.leave', 1, url='/books/', duration_ms=ms, scroll_depth=scroll,
                   payload={'pid': 'one'})  # fmt: skip
        _event('page.leave', 1, url='/books/?a=1', duration_ms=20_000, scroll_depth=40,
               payload={'pid': 'two'})  # fmt: skip
        # Sent by the script before v0.206.0, which also counted the time a tab was hidden.
        _event('page.leave', 1, url='/books/', duration_ms=9_000_000, scroll_depth=100)
        books, about = top_pages(days=7)
        self.assertEqual(
            (books['path'], books['views'], books['seconds'], books['scroll']),
            ('/books/', 2, 30, 60),
        )
        self.assertEqual(
            (about['path'], about['seconds'], about['scroll']), ('/about/', None, None)
        )


class TrafficReportTests(TestCase):
    def test_totals_against_the_period_before(self):
        _metric(0, 'sessions', 30)
        _metric(6, 'sessions', 30)
        _metric(7, 'sessions', 40)  # the period before
        _metric(14, 'sessions', 99)  # before that
        visits = {t['key']: t for t in traffic_report(days=7)['totals']}['visits']
        self.assertEqual((visits['value'], visits['before'], visits['change']), (60, 40, 50))

    def test_the_chart_has_every_day_and_the_days_before(self):
        _metric(0, 'sessions', 5)
        _metric(7, 'sessions', 3)
        points = traffic_report(days=7)['series']
        self.assertEqual(len(points), 7)
        self.assertEqual((points[-1]['value'], points[-1]['before']), (5, 3))
        self.assertEqual(points[0]['value'], 0)

    def test_today_is_by_the_hour(self):
        _visit(0, 'a')
        points = traffic_report(days=1)['series']
        self.assertEqual(len(points), 24)
        self.assertEqual(points[10]['value'], 1)

    def test_who_came_back_and_who_left_after_one_page(self):
        _visit(40, 'back')
        _visit(1, 'back', pageviews=1)
        _visit(1, 'new')
        _visit(2, 'new')
        people = traffic_report(days=30)['people']
        self.assertEqual((people['new'], people['returning'], people['one_page']), (1, 1, 33.3))

    def test_every_metric_works_on_an_empty_store(self):
        for days in (1, 7):
            for metric in ('visits', 'visitors', 'pageviews', 'sales', 'nonsense'):
                report = traffic_report(days=days, metric=metric)
                self.assertFalse(any(p['value'] for p in report['series']))

    def test_lindas_tool(self):
        _metric(0, 'sessions', 5)
        out = analytics_traffic_report_tool.handler(days=7).output
        json.dumps(out)
        self.assertEqual(out['totals']['visits'], {'now': 5, 'before': 0, 'change_pct': None})
        self.assertEqual(len(out['daily']), 7)


class ChartTests(SimpleTestCase):
    def _chart(self, values, before=None):
        before = before or [0] * len(values)
        return charts.line_chart(
            [
                {'label': str(i), 'value': v, 'before': b, 'before_label': ''}
                for i, (v, b) in enumerate(zip(values, before, strict=True))
            ],
            str,
        )

    def test_the_scale_holds_both_lines(self):
        chart = self._chart([1, 7], [12, 2])
        self.assertEqual([t['label'] for t in chart['ticks']], ['0', '5', '10', '15'])

    def test_nothing_to_draw(self):
        self.assertIsNone(self._chart([0, 0]))

    def test_whole_numbers_get_whole_ticks(self):
        self.assertEqual([t['label'] for t in self._chart([1, 0])['ticks']], ['0', '1'])


class TrafficPageTests(TestCase):
    def setUp(self):
        staff = get_user_model().objects.create_superuser(
            username='s', email='s@example.test', password='x'
        )
        self.client.force_login(staff)

    def _get(self, query=''):
        response = self.client.get(f'/dashboard/apps/analytics/overview/{query}')
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_the_chart_and_its_table(self):
        _metric(0, 'sessions', 1234)
        body = self._get('?days=7')
        self.assertIn('data-traffic-chart', body)
        self.assertIn('data-chart-table', body)

    def test_an_empty_store_and_bad_input(self):
        for query in ('', '?days=abc&metric=x', '?days=1&metric=sales', '?days=-4'):
            self.assertNotIn('data-traffic-chart', self._get(query))

    def test_top_products_are_named(self):
        Product.objects.create(
            name='A Named Book', slug='slug-x', sku='X', status='active', price=1
        )
        DailyMetric.objects.create(
            day=store_today(), metric='top_products', dimension='slug-x', value_int=3
        )
        self.assertIn('A Named Book', self._get())

    def test_real_time_counts_by_the_minute(self):
        _event('pageview', 2, url='/')
        data = self.client.get('/api/analytics/realtime.json?minutes=x').json()
        self.assertEqual(len(data['per_minute']), 30)
        self.assertEqual(sum(data['per_minute']), 1)
        page = self.client.get('/dashboard/apps/analytics/realtime/?minutes=x')
        self.assertContains(page, 'data-minutes')
