"""Duplicating a product: what the copy takes, and what must stay with the original."""

from __future__ import annotations

import tempfile
from datetime import timedelta
from io import BytesIO

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone
from djmoney.money import Money
from PIL import Image

from core.hooks import MorpheusEvents, hook_registry
from plugins.installed.catalog.duplicate import DuplicateError, duplicate_product
from plugins.installed.catalog.models import (
    Category,
    Collection,
    Product,
    ProductImage,
    ProductVariant,
)


def _png() -> bytes:
    out = BytesIO()
    Image.new('RGB', (8, 8), 'red').save(out, 'PNG')
    return out.getvalue()


class DuplicateProductTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        override = override_settings(
            MEDIA_ROOT=media.name,
            STORAGES={
                'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
                'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
            },
        )
        override.enable()
        self.addCleanup(override.disable)
        self.category = Category.objects.create(name='Tools', slug='tools')
        self.extra = Category.objects.create(name='Gifts', slug='gifts')
        self.collection = Collection.objects.create(name='Spring', slug='spring')
        self.product = Product.objects.create(
            name='Water filter',
            slug='water-filter',
            sku='WF-1',
            status='active',
            price=Money(20, 'EUR'),
            compare_at_price=Money(30, 'EUR'),
            description='<p>Clean water.</p>',
            category=self.category,
            canonical_url='https://example.com/elsewhere/',
            is_featured=True,
        )
        self.product.additional_categories.add(self.extra)
        self.product.collections.add(self.collection)
        self.product.tags.add('camping')
        self.image = ProductImage(product=self.product, alt_text='Front', is_primary=True)
        self.image.image.save('x.png', ContentFile(_png()), save=True)
        self.variant = ProductVariant.objects.create(
            product=self.product,
            name='Large',
            sku='WF-1-L',
            size='L',
            price=Money(25, 'EUR'),
            barcode='4006381333931',
            image=self.image,
        )

    def test_the_copy_is_a_draft_of_its_own(self):
        copy = duplicate_product(self.product)
        self.assertNotEqual(copy.pk, self.product.pk)
        self.assertEqual(copy.name, 'Water filter (copy)')
        self.assertEqual(copy.status, 'draft')
        self.assertNotEqual(copy.slug, self.product.slug)
        self.assertNotIn(copy.sku, ('', self.product.sku))
        self.assertEqual(copy.price, Money(20, 'EUR'))
        self.assertEqual(copy.description, '<p>Clean water.</p>')
        self.assertEqual(copy.category, self.category)
        self.assertEqual(list(copy.additional_categories.all()), [self.extra])
        self.assertEqual(list(copy.collections.all()), [self.collection])
        self.assertEqual(list(copy.tags.names()), ['camping'])

    def test_what_names_or_dates_the_original_is_left_out(self):
        self.product.status = 'draft'
        self.product.publish_at = timezone.now() + timedelta(days=1)
        self.product.save()
        copy = duplicate_product(self.product)
        self.assertEqual(copy.canonical_url, '')
        self.assertIsNone(copy.compare_at_price)
        self.assertIsNone(copy.publish_at)
        self.assertEqual(copy.variants.get().barcode, '')

    def test_photos_are_files_of_their_own(self):
        copy = duplicate_product(self.product)
        image = copy.images.get()
        self.assertEqual((image.alt_text, image.is_primary), ('Front', True))
        self.assertNotEqual(image.image.name, self.image.image.name)
        storage, name = image.image.storage, image.image.name
        copy.delete()
        self.assertFalse(storage.exists(name))
        self.assertTrue(storage.exists(self.image.image.name))

    def test_a_variant_keeps_its_price_and_points_at_the_copied_photo(self):
        variant = duplicate_product(self.product).variants.get()
        self.assertEqual((variant.name, variant.size), ('Large', 'L'))
        self.assertEqual(variant.price, Money(25, 'EUR'))
        self.assertNotEqual(variant.sku, 'WF-1-L')
        self.assertEqual(variant.image, variant.product.images.get())

    def test_a_sold_file_is_copied(self):
        self.product.digital_file.save('book.pdf', ContentFile(b'%PDF-1'), save=True)
        copy = duplicate_product(self.product)
        self.assertNotEqual(copy.digital_file.name, self.product.digital_file.name)
        with copy.digital_file.open('rb') as fh:
            self.assertEqual(fh.read(), b'%PDF-1')

    def test_a_missing_photo_file_does_not_stop_the_copy(self):
        self.image.image.storage.delete(self.image.image.name)
        self.assertEqual(duplicate_product(self.product).images.count(), 0)

    def test_twice_gives_two_products(self):
        first, second = duplicate_product(self.product), duplicate_product(self.product)
        self.assertNotEqual(first.slug, second.slug)
        self.assertNotEqual(first.sku, second.sku)

    def test_long_names_and_skus_fit(self):
        self.product.name = 'n' * 300
        self.product.save()
        ProductVariant.objects.filter(pk=self.variant.pk).update(sku='s' * 100)
        Product.objects.filter(pk=self.product.pk).update(slug='u' * 300, sku='k' * 100)
        copy = duplicate_product(Product.objects.get(pk=self.product.pk))
        self.assertLessEqual(len(copy.name), 300)
        self.assertLessEqual(len(copy.slug), 300)
        self.assertLessEqual(len(copy.sku), 100)
        self.assertLessEqual(len(copy.variants.get().sku), 100)

    def test_a_booking_listing_is_refused(self):
        Product.objects.filter(pk=self.product.pk).update(product_type='service')
        with self.assertRaises(DuplicateError):
            duplicate_product(Product.objects.get(pk=self.product.pk))

    def test_the_apps_are_told(self):
        seen = []
        before = list(hook_registry._handlers.get(MorpheusEvents.PRODUCT_DUPLICATED, []))
        self.addCleanup(
            hook_registry._handlers.__setitem__, MorpheusEvents.PRODUCT_DUPLICATED, before
        )

        def handler(source=None, product=None, **_):
            seen.append((source.pk, product.pk))

        hook_registry.register(MorpheusEvents.PRODUCT_DUPLICATED, handler)
        copy = duplicate_product(self.product)
        self.assertEqual(seen, [(self.product.pk, copy.pk)])

    def test_custom_fields_follow_but_product_codes_do_not(self):
        from plugins.installed.metafields.models import Metafield

        Metafield.objects.set(self.product, namespace='care', key='wash', value='cold')
        Metafield.objects.set(self.product, namespace='identifiers', key='ean', value='123')
        Metafield.objects.set(self.product, namespace='book', key='isbn', value='9780306406157')
        copy = duplicate_product(self.product)
        self.assertEqual(Metafield.objects.for_obj(copy), {'care.wash': 'cold'})

    def test_book_details_follow(self):
        from plugins.installed.book_product.models import BookProduct, Genre

        book, _ = BookProduct.objects.update_or_create(
            product=self.product,
            defaults={
                'author': 'Ana Perić',
                'sale_rule': 'only',
                'sale_countries': ['US'],
                'social_card_key': 'abc',
            },
        )
        genre = Genre.objects.create(name='Essays', slug='essays')
        book.genres.add(genre)
        copied = BookProduct.objects.get(product=duplicate_product(self.product))
        self.assertEqual(copied.author, 'Ana Perić')
        self.assertEqual((copied.sale_rule, copied.sale_countries), ('only', ['US']))
        self.assertEqual(list(copied.genres.all()), [genre])
        self.assertNotEqual(copied.social_card_key, 'abc')

    def test_lindas_tool(self):
        from plugins.installed.catalog.agent_tools import products_duplicate_tool

        out = products_duplicate_tool.invoke({'slug': 'water-filter', 'name': 'Filter 2'}).output
        copy = Product.objects.get(slug=out['slug'])
        self.assertEqual((copy.name, copy.status), ('Filter 2', 'draft'))
