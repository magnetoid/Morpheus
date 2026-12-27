"""The home page's sales bars follow the days the merchant picked (v0.246.0).

They were always the last 14 days, under a figure for whatever range the picker
showed, so the number and its chart described different days.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from djmoney.money import Money

TODAY = date(2026, 12, 27)  # a Sunday


def _order(total, day: date):
    from plugins.installed.orders.models import Order

    order = Order.objects.create(
        email='b@x.test',
        subtotal=Money(Decimal(total), 'EUR'),
        total=Money(Decimal(total), 'EUR'),
        status='delivered',
        payment_status='paid',
    )
    Order.objects.filter(pk=order.pk).update(
        placed_at=datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
    )
    return order


@patch('core.utils.site.store_today', return_value=TODAY)
class SalesBarTests(TestCase):
    def _bars(self, first=None, last=None):
        from plugins.installed.orders.dashboard import _sales_days

        return _sales_days(first, last)

    def test_a_week_is_a_bar_a_day_and_today_is_not_over(self, _today):
        _order(40, TODAY - timedelta(days=2))
        _order(10, TODAY)
        bars = self._bars(TODAY - timedelta(days=6), TODAY)
        self.assertEqual([b['short'] for b in bars], ['21', '22', '23', '24', '25', '26', '27'])
        self.assertEqual([b['open'] for b in bars], [False] * 6 + [True])
        self.assertEqual(bars[4]['percent'], '100.0')
        self.assertEqual(bars[6]['percent'], '25.0')
        self.assertIn('40.00', bars[4]['amount'])
        self.assertEqual(bars[4]['orders'], 1)
        # Seven bars each carry their day.
        self.assertTrue(all(b['mark'] for b in bars))

    def test_days_outside_the_window_are_not_drawn_or_counted(self, _today):
        _order(500, TODAY - timedelta(days=9))
        _order(10, TODAY - timedelta(days=1))
        bars = self._bars(TODAY - timedelta(days=6), TODAY)
        self.assertEqual(len(bars), 7)
        self.assertEqual(bars[5]['percent'], '100.0')

    def test_a_window_that_ended_has_no_open_bar(self, _today):
        _order(10, TODAY - timedelta(days=1))
        bars = self._bars(TODAY - timedelta(days=1), TODAY - timedelta(days=1))
        self.assertEqual([b['open'] for b in bars], [False])

    def test_a_quarter_is_drawn_by_the_week(self, _today):
        _order(10, TODAY - timedelta(days=80))
        _order(30, TODAY)
        bars = self._bars(TODAY - timedelta(days=89), TODAY)
        # 90 days from a Tuesday to a Sunday touch 13 Monday-to-Sunday weeks.
        self.assertEqual(len(bars), 13)
        self.assertTrue(bars[0]['label'].startswith('Week of '))
        self.assertTrue(bars[-1]['open'])
        self.assertEqual(bars[-1]['percent'], '100.0')
        # "21 Dec" is three times as wide as "21": every other week carries its label.
        self.assertEqual([i for i, b in enumerate(bars) if b['mark']], [0, 2, 4, 6, 8, 10, 12])

    def test_a_year_is_drawn_by_the_month(self, _today):
        _order(10, date(2026, 2, 3))
        _order(10, TODAY)
        bars = self._bars(date(2026, 1, 1), TODAY)
        self.assertEqual(len(bars), 12)
        self.assertEqual(bars[1]['short'], 'Feb')
        self.assertEqual(bars[1]['label'], 'February 2026')

    def test_all_time_starts_at_the_first_day_that_sold(self, _today):
        _order(10, TODAY - timedelta(days=3))
        bars = self._bars(date(2000, 1, 1), TODAY)
        self.assertEqual(len(bars), 4)

    def test_many_bars_label_only_some_and_always_the_last(self, _today):
        _order(10, TODAY - timedelta(days=29))
        _order(10, TODAY)
        bars = self._bars(TODAY - timedelta(days=29), TODAY)
        self.assertEqual(len(bars), 30)
        marked = [i for i, b in enumerate(bars) if b['mark']]
        self.assertEqual(marked, [1, 5, 9, 13, 17, 21, 25, 29])

    def test_nothing_sold_draws_nothing(self, _today):
        self.assertEqual(self._bars(TODAY - timedelta(days=6), TODAY), [])

    def test_the_home_panel_draws_the_days_the_picker_shows(self, _today):
        from types import SimpleNamespace

        from plugins.installed.orders.dashboard import on_dashboard_panels

        _order(10, TODAY - timedelta(days=20))
        _order(10, TODAY - timedelta(days=1))
        window = SimpleNamespace(
            start=datetime(2026, 12, 21, tzinfo=UTC), end=datetime(2026, 12, 28, tzinfo=UTC)
        )
        panel = on_dashboard_panels({}, date_range=window)
        self.assertEqual(len(panel['sales_days']), 7)
        self.assertEqual(sum(b['orders'] for b in panel['sales_days']), 1)
