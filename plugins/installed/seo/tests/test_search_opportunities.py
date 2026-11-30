"""Quick wins from Search Console (v0.203.0).

The Search performance page showed Google's numbers and left the merchant to
find what to do with them. ``search_console.opportunities`` reads the stored
rows for three things worth a look, judged against the store's own numbers:
queries just below the top results, pages on page one clicked far less than
the store's other pages at the same positions, and pages losing clicks. The
page and Linda's ``seo.opportunities`` show the same lists.
"""

from __future__ import annotations

import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from core.utils.site import store_today
from plugins.installed.seo import search_console as sc
from plugins.installed.seo.models import SearchConsoleRow
from plugins.installed.seo.tests.test_search_console import _KEY
from plugins.registry import app_registry


def _row(day, kind, key, clicks, impressions, position):
    SearchConsoleRow.objects.create(
        day=day, kind=kind, key=key, clicks=clicks, impressions=impressions, position=position
    )


class OpportunityTests(TestCase):
    def setUp(self):
        cache.clear()
        self.end = store_today() - timedelta(days=2)
        self.before = self.end - timedelta(days=28)
        for day in (self.end, self.before):
            _row(day, 'total', '', 100, 5000, 6)

    def test_nothing_stored_says_so(self):
        SearchConsoleRow.objects.all().delete()
        out = sc.opportunities()
        self.assertFalse(out['has_data'])
        self.assertEqual((out['near_top'], out['low_ctr'], out['losing']), ([], [], []))

    def test_queries_just_below_the_top_with_enough_impressions(self):
        _row(self.end, 'query', 'canvas tent', 2, 400, 11.0)  # page two: a win
        _row(self.end, 'query', 'tent', 40, 900, 3.0)  # already on top
        _row(self.end, 'query', 'rare tent', 0, 5, 12.0)  # too few to act on
        _row(self.end, 'query', 'far tent', 0, 300, 35.0)  # too far down
        out = sc.opportunities(days=28)
        self.assertEqual([r['key'] for r in out['near_top']], ['canvas tent'])
        self.assertEqual(out['near_top'][0]['position'], 11.0)

    def test_a_page_clicked_far_less_than_the_stores_other_pages_there(self):
        # The store's pages at positions 1-3 get 10% of their impressions as clicks.
        _row(self.end, 'page', '/a/', 50, 500, 2.0)
        _row(self.end, 'page', '/b/', 50, 500, 2.0)
        _row(self.end, 'page', '/weak/', 4, 400, 2.0)  # 1%: well under half of 10%
        _row(self.end, 'page', '/fine/', 30, 400, 2.0)  # 7.5%
        out = sc.opportunities(days=28)
        self.assertEqual([r['key'] for r in out['low_ctr']], ['/weak/'])
        weak = out['low_ctr'][0]
        self.assertEqual(weak['ctr'], 1.0)
        # The other pages there: 130 clicks of 1400 impressions.
        self.assertEqual(weak['expected_ctr'], 9.3)
        self.assertEqual(weak['missed'], round(400 * 130 / 1400 - 4))

    def test_too_little_to_compare_with_says_nothing(self):
        _row(self.end, 'page', '/a/', 5, 100, 2.0)
        _row(self.end, 'page', '/weak/', 0, 150, 2.0)
        self.assertEqual(sc.opportunities(days=28)['low_ctr'], [])

    def test_pages_that_lost_clicks_against_the_period_before(self):
        _row(self.before, 'page', '/falling/', 40, 800, 3.0)
        _row(self.end, 'page', '/falling/', 12, 700, 7.0)
        _row(self.before, 'page', '/steady/', 40, 800, 3.0)
        _row(self.end, 'page', '/steady/', 35, 800, 3.0)
        _row(self.before, 'page', '/gone/', 15, 300, 4.0)  # no clicks now at all
        out = sc.opportunities(days=28)
        self.assertTrue(out['compared'])
        self.assertEqual(
            out['losing'],
            [
                {'key': '/falling/', 'clicks': 12, 'before': 40, 'lost': 28},
                {'key': '/gone/', 'clicks': 0, 'before': 15, 'lost': 15},
            ],
        )

    def test_without_the_period_before_nothing_is_called_losing(self):
        SearchConsoleRow.objects.filter(day=self.before).delete()
        out = sc.opportunities(days=28)
        self.assertFalse(out['compared'])
        self.assertEqual(out['losing'], [])


class SurfaceTests(TestCase):
    def setUp(self):
        cache.clear()
        end = store_today() - timedelta(days=2)
        _row(end, 'total', '', 10, 1000, 9)
        _row(end, 'query', 'canvas tent', 2, 400, 11.0)

    def test_linda_reads_the_same_lists(self):
        from plugins.installed.seo.agent_tools import opportunities_tool

        out = opportunities_tool.invoke({'days': 28}).output
        self.assertFalse(out['connected'])
        self.assertIn('Settings → SEO', out['note'])
        self.assertEqual(out['near_top'][0]['key'], 'canvas tent')
        json.dumps(out)  # dates come as text

    def test_the_tool_is_offered_with_the_seo_skill(self):
        from core.agents import agent_registry

        tool = agent_registry.get_tool('seo.opportunities')
        self.assertIsNotNone(tool)
        self.assertEqual(list(tool.scopes), ['seo.read'])
        self.assertFalse(tool.requires_approval)

    def test_the_page_shows_the_quick_wins(self):
        seo = app_registry.get('seo')
        seo.set_config('search_console_key', json.dumps(_KEY))
        self.addCleanup(seo.set_config, 'search_console_key', '')
        self.addCleanup(seo.invalidate_config_cache)
        staff = get_user_model().objects.create_superuser(
            username='wins', email='wins@example.com', password='x'
        )
        self.client.force_login(staff)
        resp = self.client.get('/dashboard/seo/search-performance/', {'days': 28})
        self.assertNotContains(resp, 'data-search-console-connect')
        self.assertContains(resp, 'data-search-quick-wins')
        self.assertContains(resp, 'canvas tent')
