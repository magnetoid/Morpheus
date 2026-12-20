"""CSV files whose rows carry variants and photos, in and out (v0.227.0)."""

from __future__ import annotations

import csv
import io
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from djmoney.money import Money
from PIL import Image

from plugins.installed.catalog.models import Product, ProductImage, ProductVariant
from plugins.installed.catalog.options import options_of
from plugins.installed.catalog.variants import ensure_stock_variant
from plugins.installed.importers.adapters.csv_products import (
    CsvProductImporter,
    export_products_csv,
    read_rows,
)
from plugins.installed.importers.models import ImportRun
from plugins.installed.inventory.models import StockLevel

DOWNLOAD = 'plugins.installed.catalog.services.images._download'


def png() -> bytes:
    out = io.BytesIO()
    Image.new('RGB', (4, 4), 'red').save(out, 'PNG')
    return out.getvalue()


def run(*rows):
    return CsvProductImporter(rows=list(rows)).run()


SHIRT = {'slug': 'shirt', 'sku': 'SHIRT', 'name': 'Shirt', 'price': '20', 'currency': 'EUR'}


class VariantRowTests(TestCase):
    def rows(self):
        return [
            {
                **SHIRT,
                'status': 'active',
                'description': '<p>Linen</p>',
                'option1_name': 'Size',
                'option1_value': 'S',
                'option2_name': 'Colour',
                'option2_value': 'Red',
                'variant_sku': 'SHIRT-S',
                'stock': '4',
            },
            {
                'slug': 'shirt',
                'option1_value': 'M',  # the option names carry down
                'option2_value': 'Red',
                'variant_sku': 'SHIRT-M',
                'variant_price': '22',
                'variant_barcode': '4006381333931',
                'stock': '6',
            },
        ]

    def test_rows_of_one_address_are_one_product(self):
        summary = run(*self.rows())
        self.assertEqual(summary.errors, [])
        self.assertEqual(
            (summary.counts['product_upserted'], summary.counts['variant_created']), (1, 2)
        )
        product = Product.objects.get()
        self.assertEqual((product.product_type, product.status), ('variable', 'active'))
        small, medium = product.variants.order_by('sort_order')
        self.assertEqual(options_of(medium), {'Size': 'M', 'Colour': 'Red'})
        self.assertEqual((small.name, small.price), ('S / Red', Money(20, 'EUR')))
        self.assertEqual((medium.price, medium.barcode), (Money(22, 'EUR'), '4006381333931'))
        stock = dict(StockLevel.objects.values_list('variant__sku', 'quantity'))
        self.assertEqual(stock, {'SHIRT-S': 4, 'SHIRT-M': 6})

    def test_again_changes_nothing_twice(self):
        run(*self.rows())
        summary = run(*self.rows())
        self.assertEqual(summary.counts['variant_updated'], 2)
        self.assertEqual(ProductVariant.objects.count(), 2)

    def test_a_blank_cell_leaves_the_variants_own(self):
        run(*self.rows())
        run({'slug': 'shirt', 'variant_sku': 'SHIRT-M', 'variant_price': '30'})
        medium = ProductVariant.objects.get(sku='SHIRT-M')
        self.assertEqual((medium.price, medium.barcode), (Money(30, 'EUR'), '4006381333931'))
        self.assertEqual(options_of(medium)['Size'], 'M')

    def test_without_a_sku_the_options_say_which_variant(self):
        run(*self.rows())
        run(
            {
                'slug': 'shirt',
                'option1_name': 'size',
                'option1_value': 'm',
                'option2_name': 'colour',
                'option2_value': 'red',
                'variant_price': '31',
            }
        )
        self.assertEqual(ProductVariant.objects.count(), 2)
        self.assertEqual(ProductVariant.objects.get(sku='SHIRT-M').price, Money(31, 'EUR'))

    def test_a_named_edition_needs_no_options(self):
        run(SHIRT, {'slug': 'shirt', 'variant_name': 'Signed', 'variant_active': 'no'})
        variant = ProductVariant.objects.get()
        self.assertEqual((variant.name, variant.is_active), ('Signed', False))
        self.assertEqual(variant.sku, 'SHIRT-SIGNED')

    def test_a_download_edition_ships_nothing(self):
        run({**SHIRT, 'variant_name': 'PDF', 'variant_type': 'digital', 'variant_price': '0'})
        variant = ProductVariant.objects.get()
        self.assertFalse(variant.requires_shipping)
        self.assertTrue(variant.is_free)

    def test_the_hidden_default_variant_steps_aside(self):
        run(SHIRT)
        default = ensure_stock_variant(Product.objects.get())
        run(*self.rows())
        default.refresh_from_db()
        self.assertFalse(default.is_active)

    def test_one_bad_row_leaves_its_product_out_whole(self):
        rows = self.rows()
        rows[1]['variant_price'] = 'lots'
        summary = run(*rows, {'sku': 'LAMP', 'name': 'Lamp', 'price': '5'})
        self.assertEqual(list(Product.objects.values_list('sku', flat=True)), ['LAMP'])
        self.assertIn('shirt', summary.errors[0])
        self.assertIn('lots', summary.errors[0])

    def test_another_products_variant_sku_is_refused(self):
        run(*self.rows())
        summary = run(
            {'sku': 'LAMP', 'name': 'Lamp', 'variant_name': 'Tall', 'variant_sku': 'SHIRT-S'}
        )
        self.assertIn('SHIRT-S', summary.errors[0])
        self.assertFalse(Product.objects.filter(sku='LAMP').exists())

    def test_two_skus_for_one_address_are_refused(self):
        summary = run(SHIRT, {**SHIRT, 'sku': 'SHIRT-2'})
        self.assertIn('variant_sku', summary.errors[0])
        self.assertFalse(Product.objects.exists())


class ProductRowTests(TestCase):
    def test_a_price_only_file_changes_only_the_price(self):
        run({**SHIRT, 'status': 'active', 'description': '<p>Linen</p>', 'is_featured': '1'})
        summary = run({'sku': 'SHIRT', 'price': '25'})
        self.assertEqual(summary.errors, [])
        product = Product.objects.get()
        self.assertEqual(product.price, Money(25, 'EUR'))
        self.assertEqual(
            (product.status, product.slug, product.description, product.is_featured),
            ('active', 'shirt', '<p>Linen</p>', True),
        )

    def test_a_renamed_product_keeps_its_address(self):
        run(SHIRT)
        run({'sku': 'SHIRT', 'name': 'Linen shirt'})
        self.assertEqual(Product.objects.get().slug, 'shirt')

    def test_another_products_address_is_refused(self):
        run(SHIRT, {'sku': 'LAMP', 'name': 'Lamp', 'price': '5'})
        summary = run({'sku': 'LAMP', 'slug': 'shirt'})
        self.assertIn('another product has the slug', summary.errors[0])

    @override_settings(STORE_CURRENCY='EUR')
    def test_no_currency_means_the_stores(self):
        run({'sku': 'A', 'name': 'A', 'price': '5'})
        self.assertEqual(Product.objects.get().price, Money(5, 'EUR'))

    def test_a_new_currency_is_stored(self):
        run(SHIRT)
        run({'sku': 'SHIRT', 'price': '20', 'currency': 'usd'})
        self.assertEqual(Product.objects.get().price, Money(20, 'USD'))

    def test_a_new_currency_needs_the_compare_at_price_too(self):
        run({**SHIRT, 'compare_at_price': '30'})
        summary = run({'sku': 'SHIRT', 'price': '20', 'currency': 'USD'})
        self.assertIn('compare_at_price', summary.errors[0])
        product = Product.objects.get()
        self.assertEqual(
            (product.price, product.compare_at_price), (Money(20, 'EUR'), Money(30, 'EUR'))
        )
        run({'sku': 'SHIRT', 'price': '20', 'currency': 'USD', 'compare_at_price': '28'})
        self.assertEqual(Product.objects.get().compare_at_price, Money(28, 'USD'))

    def test_what_is_not_a_value_is_an_error_not_a_zero(self):
        for bad in (
            {'price': '9,50'},
            {'price': 'NaN'},
            {'price': '-1'},
            {'currency': 'EURO'},
            {'status': 'live'},
            {'product_type': 'service'},
            {'weight': 'heavy'},
            {'slug': 'a shirt!'},
            {'category_slug': 'men/shirts'},
        ):
            with self.subTest(bad):
                summary = run({**SHIRT, **bad})
                self.assertEqual(len(summary.errors), 1)
                self.assertFalse(Product.objects.exists())

    def test_two_products_without_a_sku(self):
        summary = run({'name': 'Lamp', 'price': '5'}, {'name': 'Rug', 'price': '6'})
        self.assertEqual(summary.errors, [])
        self.assertEqual(Product.objects.exclude(sku='').count(), 2)


class PhotoTests(TestCase):
    URL = 'https://cdn.example.com/a/front.png'

    def setUp(self):
        self.enterContext(self.settings(CELERY_TASK_ALWAYS_EAGER=True))
        patcher = mock.patch(DOWNLOAD, return_value=(png(), 'image/png', 'front.png'))
        self.download = patcher.start()
        self.addCleanup(patcher.stop)

    def load(self, *rows):
        with self.captureOnCommitCallbacks(execute=True):
            return run(*rows)

    def test_photos_are_fetched_once(self):
        rows = [
            {
                **SHIRT,
                'variant_name': 'Red',
                'variant_image_url': self.URL,
                'image_url': self.URL,
                'image_alt': 'A red shirt',
            },
            {'slug': 'shirt', 'image_url': 'https://cdn.example.com/a/back.png'},
        ]
        self.load(*rows)
        front, back = ProductImage.objects.order_by('sort_order')
        self.assertEqual((front.alt_text, front.is_primary), ('A red shirt', True))
        self.assertFalse(back.is_primary)
        self.assertEqual(ProductVariant.objects.get().image, front)
        self.load(*rows)
        self.assertEqual(ProductImage.objects.count(), 2)
        self.assertEqual(self.download.call_count, 2)

    def test_a_photo_that_cannot_be_fetched_is_named_on_the_run(self):
        from plugins.installed.catalog.services._helpers import PublishError

        self.download.side_effect = PublishError('image_url download failed: 404')
        self.load({**SHIRT, 'image_url': self.URL})
        self.assertTrue(Product.objects.exists())
        self.assertIn(self.URL, ImportRun.objects.get().errors[0])

    def test_what_is_no_picture_is_refused(self):
        self.download.return_value = (b'<html>', 'image/png', 'front.png')
        self.load({**SHIRT, 'image_url': self.URL})
        self.assertFalse(ProductImage.objects.exists())
        self.assertTrue(ImportRun.objects.get().errors)

    def test_the_export_comes_back_in_unchanged(self):
        self.load(
            {
                **SHIRT,
                'description': '<p>Linen, "fine"</p>',
                'option1_name': 'Size',
                'option1_value': 'S',
                'variant_weight': '0.2',
                'variant_length': '30',
                'image_url': self.URL,
                'variant_image_url': self.URL,
            },
            {'slug': 'shirt', 'option1_value': 'M', 'variant_price': '22'},
            {'slug': 'shirt', 'variant_name': 'PDF', 'variant_type': 'digital'},
            {'sku': 'LAMP', 'name': 'Lamp', 'price': '5', 'product_type': 'digital'},
        )
        calls = self.download.call_count
        before = export_products_csv()
        rows = list(csv.DictReader(io.StringIO(before)))
        shirt = [r for r in rows if r['slug'] == 'shirt']
        self.assertEqual(len(shirt), 3)
        self.assertEqual(len([r for r in shirt if r['name']]), 1)
        self.assertTrue(shirt[0]['image_url'].startswith('http'))
        summary = self.load(*rows)
        self.assertEqual(summary.errors, [])
        self.assertEqual(export_products_csv(), before)
        self.assertEqual(self.download.call_count, calls)
        # And into a store that has none of it.
        Product.objects.all().delete()
        self.load(*rows)
        again = list(csv.DictReader(io.StringIO(export_products_csv())))
        for row in (*rows, *again):
            for column in ('image_url', 'variant_image_url'):
                row[column] = bool(row[column])
        key = lambda r: (r['slug'], r['variant_sku'])  # noqa: E731
        self.assertEqual(sorted(again, key=key), sorted(rows, key=key))


class FileTests(TestCase):
    def test_what_excel_writes(self):
        rows, unknown = read_rows('sku;name;Price;colour\nA;Lamp;5;red\n'.encode('utf-8-sig'))
        self.assertEqual(rows[0]['sku'], 'A')
        self.assertEqual(rows[0]['price'], '5')
        self.assertEqual(unknown, ['colour'])

    def test_a_file_that_is_not_utf8_or_has_no_known_column(self):
        for data in ('sku,name\nA,Čaša\n'.encode('cp1250'), b'foo,bar\n1,2\n', b''):
            with self.subTest(data), self.assertRaises(ValueError):
                read_rows(data)

    def test_the_page_imports_reports_and_exports(self):
        self.client.force_login(
            get_user_model().objects.create_user(
                username='s', email='s@example.com', password='x-Pass-123', is_staff=True
            )
        )
        data = b'sku,name,price,shade\nA,Lamp,5,red\nB,Rug,lots,\n'
        page = self.client.post(
            '/dashboard/import/csv/', {'csv': SimpleUploadedFile('p.csv', data)}
        )
        self.assertContains(page, 'shade')
        self.assertContains(page, 'lots')
        self.assertEqual(Product.objects.get().price.amount, Decimal('5'))
        self.assertContains(self.client.get('/dashboard/import/csv/'), 'Recent imports')
        out = self.client.get('/dashboard/import/csv/export/')
        self.assertIn('variant_sku', out.content.decode())
        bad = self.client.post('/dashboard/import/csv/', {'csv': ContentFile(b'', name='p.csv')})
        self.assertEqual(bad.status_code, 200)
