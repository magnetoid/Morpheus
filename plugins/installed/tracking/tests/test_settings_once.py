"""A page reads the tracking settings once, not once per tag (v0.243.1)."""

# ruff: noqa: PLC0415
from __future__ import annotations

from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext

from core.errors.context import current_request


class TrackingSettingsOncePerRequestTests(TestCase):
    def _reads(self, ctx):
        return [q for q in ctx.captured_queries if 'tracking_trackingsettings' in q['sql']]

    def test_the_second_tag_of_a_request_reads_nothing(self):
        from plugins.installed.tracking.models import TrackingSettings

        TrackingSettings.get_solo()
        token = current_request.set(RequestFactory().get('/'))
        self.addCleanup(current_request.reset, token)
        first = TrackingSettings.get_solo()
        with CaptureQueriesContext(connection) as ctx:
            second = TrackingSettings.get_solo()
        self.assertIs(first, second)
        self.assertEqual(self._reads(ctx), [])

    def test_outside_a_request_every_call_reads(self):
        from plugins.installed.tracking.models import TrackingSettings

        TrackingSettings.get_solo()
        with CaptureQueriesContext(connection) as ctx:
            TrackingSettings.get_solo()
        self.assertTrue(self._reads(ctx))
