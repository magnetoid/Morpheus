"""The store settings row is read once for the request being served (v0.204.2).

Each reader asked the database, so a dashboard page read the same row up to eight
times. `StoreSettings.current()` keeps the row on the request; a save or delete in
that request drops it, and a task or shell outside a request reads every time.
"""

from __future__ import annotations

from django.test import RequestFactory, TestCase

from core.errors.context import current_request
from core.models import StoreSettings


class StoreSettingsPerRequestTests(TestCase):
    def setUp(self):
        StoreSettings.objects.create(store_name='Shop')

    def _serve(self):
        token = current_request.set(RequestFactory().get('/'))
        self.addCleanup(current_request.reset, token)

    def test_a_request_reads_the_row_once(self):
        self._serve()
        with self.assertNumQueries(1):
            self.assertEqual(StoreSettings.get('store_name'), 'Shop')
            StoreSettings.get('store_name')
            StoreSettings.current()

    def test_a_save_in_the_request_is_read_back(self):
        self._serve()
        StoreSettings.get('store_name')
        row = StoreSettings.objects.get()
        row.store_name = 'Renamed'
        row.save()
        self.assertEqual(StoreSettings.get('store_name'), 'Renamed')

    def test_a_delete_in_the_request_is_read_back(self):
        self._serve()
        StoreSettings.current()
        StoreSettings.objects.get().delete()
        self.assertIsNone(StoreSettings.current())

    def test_the_next_request_sees_another_process_save(self):
        self._serve()
        StoreSettings.get('store_name')
        StoreSettings.objects.update(store_name='Elsewhere')
        self._serve()
        self.assertEqual(StoreSettings.get('store_name'), 'Elsewhere')

    def test_outside_a_request_every_read_asks_the_database(self):
        with self.assertNumQueries(2):
            StoreSettings.get('store_name')
            StoreSettings.get('store_name')
