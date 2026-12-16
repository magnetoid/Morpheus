"""The CSV's size and customs columns: imported, exported, and left alone when blank."""

from __future__ import annotations

import csv
import io
from decimal import Decimal

from django.test import TestCase

from plugins.installed.catalog.models import Product
from plugins.installed.importers.adapters.csv_products import (
    CsvProductImporter,
    export_products_csv,
)

ROW = {'sku': 'CSV-1', 'name': 'Candle', 'price': '9.50', 'status': 'active'}


class CsvShippingDetailTests(TestCase):
    def test_they_come_in_go_out_and_survive_a_blank(self):
        CsvProductImporter(
            rows=[
                {
                    **ROW,
                    'length': '20',
                    'size_unit': 'in',
                    'hs_code': '3406.00',
                    'origin_country': 'me',
                }
            ]
        ).run()
        product = Product.objects.get()
        self.assertEqual((product.length, product.hs_code), (Decimal('20'), '340600'))
        (row,) = csv.DictReader(io.StringIO(export_products_csv()))
        self.assertEqual((row['length'], row['width'], row['size_unit']), ('20.00', '', 'in'))
        self.assertEqual(row['origin_country'], 'ME')
        CsvProductImporter(rows=[{**ROW, 'hs_code': '', 'length': ''}]).run()
        product.refresh_from_db()
        self.assertEqual((product.length, product.hs_code), (Decimal('20'), '340600'))

    def test_a_bad_code_is_reported_on_its_row(self):
        summary = CsvProductImporter(rows=[{**ROW, 'hs_code': 'candles'}]).run()
        self.assertIn('HS code', summary.errors[0])
