"""Cloudflare purge service tests using a fake API client."""

from __future__ import annotations

from unittest import mock

from django.db import transaction
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.cloudflare.app import _changed
from plugins.installed.cloudflare.models import (
    CacheInvalidation,
    CloudflareAccount,
    CloudflareZone,
)
from plugins.installed.cloudflare.services import (
    CloudflareClient,
    CloudflareError,
    purge_everything,
    purge_urls,
)


class _FakeSession:
    def __init__(self, *, raise_on=None) -> None:
        self.calls: list[tuple[str, dict]] = []
        self._raise_on = raise_on

    def request(self, method: str, path: str, *, payload: dict = None, params: dict = None) -> dict:
        # Mirrors CloudflareClient._request → session.request(method, path, ...).
        self.calls.append((path, payload))
        if self._raise_on and self._raise_on in path:
            raise CloudflareError('boom')
        return {'success': True, 'result': {'id': 'inv-123'}}


class CloudflarePurgeTests(TestCase):
    def setUp(self) -> None:
        self.account = CloudflareAccount.objects.create(label='t', api_token='tok')
        self.zone = CloudflareZone.objects.create(
            account=self.account,
            zone_id='zone-1',
            domain='shop.example',
        )

    def test_purge_urls_records_succeeded_invalidation(self):
        session = _FakeSession()
        client = CloudflareClient(api_token='tok', session=session)
        inv = purge_urls(
            zone=self.zone,
            urls=['https://shop.example/p/x'],
            triggered_by='test',
            client=client,
        )
        self.assertEqual(inv.status, 'succeeded')
        self.assertEqual(inv.scope, 'urls')
        self.assertEqual(len(session.calls), 1)
        self.assertIn('purge_cache', session.calls[0][0])

    def test_purge_everything_records_purge_everything_scope(self):
        session = _FakeSession()
        client = CloudflareClient(api_token='tok', session=session)
        inv = purge_everything(zone=self.zone, client=client)
        self.assertEqual(inv.scope, 'purge_everything')
        self.assertEqual(inv.status, 'succeeded')
        self.assertEqual(session.calls[0][1], {'purge_everything': True})

    def test_failed_purge_records_error(self):
        session = _FakeSession(raise_on='purge_cache')
        client = CloudflareClient(api_token='tok', session=session)
        inv = purge_urls(zone=self.zone, urls=['https://x'], client=client)
        self.assertEqual(inv.status, 'failed')
        self.assertIn('boom', inv.error_message)

    def test_zone_last_purge_at_updates_on_success(self):
        session = _FakeSession()
        client = CloudflareClient(api_token='tok', session=session)
        purge_urls(zone=self.zone, urls=['https://shop.example/'], client=client)
        self.zone.refresh_from_db()
        self.assertIsNotNone(self.zone.last_purge_at)


class CloudflareClientErrorTests(TestCase):
    def test_purge_requires_at_least_one_target(self):
        client = CloudflareClient(api_token='tok', session=_FakeSession())
        with self.assertRaises(ValueError):
            client.purge_cache('zone-1')


class CloudflareInvalidationCounterTests(TestCase):
    def test_invalidation_count_increments(self):
        account = CloudflareAccount.objects.create(label='c', api_token='tok')
        zone = CloudflareZone.objects.create(account=account, zone_id='z', domain='a.example')
        client = CloudflareClient(api_token='tok', session=_FakeSession())
        purge_urls(zone=zone, urls=['https://a.example/p/1'], client=client)
        purge_urls(zone=zone, urls=['https://a.example/p/2'], client=client)
        self.assertEqual(CacheInvalidation.objects.filter(zone=zone).count(), 2)


class ProductPurgeTests(TestCase):
    def test_many_products_in_one_transaction_share_their_purges_after_it(self):
        from plugins.installed.catalog.models import Product

        account = CloudflareAccount.objects.create(label='c', api_token='tok')
        CloudflareZone.objects.create(
            account=account, zone_id='z', domain='a.example', auto_purge_on_product_update=True
        )
        # Products of earlier tests in this process, rolled back with their saves.
        _changed.__dict__.pop('products', None)
        session = _FakeSession()
        client = CloudflareClient(api_token='tok', session=session)
        with (
            mock.patch('plugins.installed.cloudflare.services._client_for', return_value=client),
            self.captureOnCommitCallbacks(execute=True),
        ):
            with transaction.atomic():
                for n in range(40):
                    Product.objects.create(
                        name=f'P{n}', slug=f'p{n}', sku=f'P{n}', price=Money(1, 'EUR')
                    )
            self.assertEqual(session.calls, [])
        files = [c[1]['files'] for c in session.calls if 'files' in c[1]]
        self.assertEqual([len(f) for f in files], [30, 10])
        self.assertIn('https://a.example/products/p39/', files[1])
        tags = [t for c in session.calls for t in c[1].get('tags', ())]
        self.assertEqual(len(tags), 80)
        self.assertLessEqual(max(len(c[1].get('tags', ())) for c in session.calls), 30)
