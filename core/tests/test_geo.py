"""One answer to "which country is this visit from?" (core/geo.py).

Cloudflare's label wins where a store is behind it; elsewhere the store looks the
visitor's address up in a country database on its own server, so Dawnchild, Hyper
and any self-hosted store learn the country too. No address leaves the server.
"""

from __future__ import annotations

import gzip
import io
import tempfile
import urllib.error
from datetime import date
from pathlib import Path
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, override_settings

from core import geo, geo_fetch


class _Reader:
    def __init__(self, table):
        self.table = table
        self.asked = []

    def get(self, ip):
        self.asked.append(ip)
        code = self.table.get(ip)
        return {'country': {'iso_code': code}} if code else None


def _request(**meta):
    return RequestFactory().get('/', **meta)


class CountryTests(SimpleTestCase):
    def setUp(self):
        self.reader = _Reader({'93.87.1.1': 'RS', '81.2.69.142': 'GB'})
        patcher = mock.patch.object(geo, '_reader', return_value=self.reader)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_cloudflare_label_wins_without_a_lookup(self):
        r = _request(HTTP_CF_IPCOUNTRY='me', HTTP_X_FORWARDED_FOR='93.87.1.1')
        self.assertEqual(geo.country(r), 'ME')
        self.assertEqual(self.reader.asked, [])

    def test_without_cloudflare_the_address_is_looked_up(self):
        self.assertEqual(geo.country(_request(HTTP_X_FORWARDED_FOR='93.87.1.1, 10.0.0.2')), 'RS')
        self.assertEqual(geo.country(_request(REMOTE_ADDR='81.2.69.142')), 'GB')

    def test_an_unknown_or_tor_label_falls_back_to_the_lookup(self):
        for label in ('XX', 'T1', 'nonsense'):
            with self.subTest(label=label):
                r = _request(HTTP_CF_IPCOUNTRY=label, HTTP_X_FORWARDED_FOR='93.87.1.1')
                self.assertEqual(geo.country(r), 'RS')

    def test_a_private_address_is_never_looked_up(self):
        for ip in ('10.0.0.5', '127.0.0.1', '192.168.1.4', '::1'):
            with self.subTest(ip=ip):
                self.assertEqual(geo.country(_request(REMOTE_ADDR=ip)), '')
        self.assertEqual(self.reader.asked, [])

    def test_an_address_the_database_does_not_know_gives_none(self):
        self.assertEqual(geo.country(_request(REMOTE_ADDR='8.8.4.4')), '')

    def test_no_request_gives_none(self):
        self.assertEqual(geo.country(None), '')


class NoDatabaseTests(SimpleTestCase):
    def _dir(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(geo.forget)
        return d.name

    def test_a_store_without_the_file_knows_no_country(self):
        d = self._dir()
        with override_settings(GEOIP_COUNTRY_DB=str(Path(d) / 'missing.mmdb')):
            geo.forget()
            self.assertFalse(geo.in_use())
            self.assertEqual(geo.country(_request(REMOTE_ADDR='93.87.1.1')), '')

    def test_an_unreadable_file_knows_no_country(self):
        bad = Path(self._dir()) / 'country.mmdb'
        bad.write_bytes(b'not a database')
        with override_settings(GEOIP_COUNTRY_DB=str(bad)):
            geo.forget()
            self.assertEqual(geo.country(_request(REMOTE_ADDR='93.87.1.1')), '')


class ReadersAskTheOneRuleTests(SimpleTestCase):
    """Analytics, the sale-country rule and markets all ask core.geo."""

    def setUp(self):
        patcher = mock.patch.object(geo, '_reader', return_value=_Reader({'93.87.1.1': 'RS'}))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_analytics_files_the_visit_under_the_looked_up_country(self):
        from plugins.installed.analytics.services import page_arrival

        arrival = page_arrival(_request(REMOTE_ADDR='93.87.1.1'), referrer='', landing='/')
        self.assertEqual(arrival.get('cc'), 'RS')

    def test_the_sale_rule_reads_the_looked_up_country(self):
        from core.sale_countries import connection_country

        self.assertEqual(connection_country(_request(REMOTE_ADDR='93.87.1.1')), 'RS')

    def test_a_verified_api_client_still_has_no_connection_country(self):
        from core.sale_countries import connection_country

        r = _request(REMOTE_ADDR='93.87.1.1')
        r._morph_token_valid = True
        self.assertEqual(connection_country(r), '')

    def test_markets_read_the_looked_up_country(self):
        from plugins.installed.markets.services import _country_from_request

        self.assertEqual(_country_from_request(_request(REMOTE_ADDR='93.87.1.1')), 'RS')


def _gz(data: bytes) -> bytes:
    return gzip.compress(data)


class FetchTests(SimpleTestCase):
    """The monthly download replaces the file only with one that reads."""

    def _opener(self, answers):
        asked = []

        def opener(url, timeout=None):
            asked.append(url)
            body = answers.get(url)
            if body is None:
                raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
            return io.BytesIO(body)

        return opener, asked

    def test_this_month_then_last_month(self):
        last = geo_fetch.url_for(date(2026, 11, 1))
        opener, asked = self._opener({last: _gz(b'database bytes')})
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / 'country.mmdb'
            ok = geo_fetch.fetch(
                dest, today=date(2026, 12, 2), opener=opener, validate=lambda p: True
            )
            self.assertTrue(ok)
            self.assertEqual(dest.read_bytes(), b'database bytes')
        self.assertEqual(asked, [geo_fetch.url_for(date(2026, 12, 1)), last])
        self.assertIn('download.db-ip.com/free/dbip-country-lite-2026-11.mmdb.gz', last)

    def test_a_file_that_does_not_read_keeps_the_old_one(self):
        url = geo_fetch.url_for(date(2026, 12, 1))
        opener, _ = self._opener({url: _gz(b'garbage')})
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / 'country.mmdb'
            dest.write_bytes(b'the old database')
            self.assertFalse(geo_fetch.fetch(dest, today=date(2026, 12, 2), opener=opener))
            self.assertEqual(dest.read_bytes(), b'the old database')
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ['country.mmdb'])

    def test_nothing_to_download_changes_nothing(self):
        opener, _ = self._opener({})
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / 'country.mmdb'
            self.assertFalse(geo_fetch.fetch(dest, today=date(2026, 12, 2), opener=opener))
            self.assertFalse(dest.exists())

    def test_the_monthly_refresh_is_scheduled(self):
        from django.conf import settings

        tasks = {e['task'] for e in settings.CELERY_BEAT_SCHEDULE.values()}
        self.assertIn('core.tasks.update_geoip_database', tasks)


class CreditTests(SimpleTestCase):
    """DB-IP's licence (CC BY 4.0) asks for a credit beside the countries it fills."""

    def test_both_country_reports_carry_the_credit_behind_the_switch(self):
        base = Path('plugins/installed/analytics/templates/analytics')
        for name, guard in (
            ('overview.html', "b.by == 'country' and geo_credit"),
            ('sources.html', "report.by == 'country' and geo_credit"),
        ):
            with self.subTest(template=name):
                src = (base / name).read_text()
                self.assertIn(guard, src)
                self.assertIn('IP Geolocation by DB-IP', src)

    def test_the_views_say_whether_it_is_in_use(self):
        from plugins.installed.analytics import views

        with mock.patch.object(geo, '_reader', return_value=_Reader({})):
            self.assertTrue(views._geo_credit())
        with mock.patch.object(geo, '_reader', return_value=None):
            self.assertFalse(views._geo_credit())


class SharedVolumeTests(SimpleTestCase):
    """The worker refreshes the file; web must read that same file."""

    def test_web_and_worker_share_the_geo_volume(self):
        import re

        compose = Path('docker-compose.yml').read_text()

        def service(name):
            return re.search(rf'^  {name}:\n(.*?)(?=^  \S|^\S)', compose, re.M | re.S).group(1)

        for name in ('web', 'worker'):
            with self.subTest(service=name):
                self.assertIn('- geo_data:/app/geo', service(name))
        self.assertRegex(compose, r'(?m)^volumes:(?:\n  \w+:)*\n  geo_data:')
