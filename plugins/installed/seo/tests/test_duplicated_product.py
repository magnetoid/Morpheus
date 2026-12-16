"""A copied product's search settings: what it takes, and what stays the original's."""

from __future__ import annotations

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.duplicate import duplicate_product
from plugins.installed.catalog.models import Product
from plugins.installed.seo.models import Redirect, SeoMeta


class DuplicatedProductTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Lamp', slug='lamp', sku='L', price=Money(10, 'EUR'), status='active'
        )

    def test_a_title_nobody_wrote_follows_the_new_name(self):
        copy = duplicate_product(self.product)
        self.assertEqual(SeoMeta.for_obj(copy).title, '')

    def test_what_the_merchant_wrote_is_copied(self):
        meta = SeoMeta.for_obj(self.product)
        meta.title = 'The quiet lamp'
        meta.robots = 'noindex, follow'
        meta.schema_blocks = [{'type': 'FAQPage', 'data': {}}]
        meta.canonical_url = 'https://example.com/lamp/'
        meta.ai_answer = 'Rated 4.8 by buyers.'
        meta.auto_filled = False
        meta.save()
        copied = SeoMeta.for_obj(duplicate_product(self.product))
        self.assertEqual((copied.title, copied.robots), ('The quiet lamp', 'noindex, follow'))
        self.assertEqual(copied.schema_blocks, [{'type': 'FAQPage', 'data': {}}])
        self.assertEqual((copied.canonical_url, copied.ai_answer), ('', ''))
        self.assertFalse(copied.auto_filled)

    def test_without_a_row_the_products_own_settings_speak(self):
        SeoMeta.for_obj(self.product).delete()
        Product.objects.filter(pk=self.product.pk).update(noindex=True)
        copy = duplicate_product(Product.objects.get(pk=self.product.pk))
        self.assertTrue(copy.noindex)
        self.assertIsNone(SeoMeta.for_obj(copy))

    def test_a_long_name_fits_the_title(self):
        long = Product.objects.create(name='n' * 300, slug='long', sku='N', price=Money(1, 'EUR'))
        self.assertLessEqual(len(SeoMeta.for_obj(long).title), 200)

    def test_an_old_redirect_does_not_take_the_copys_address(self):
        first = duplicate_product(self.product)
        taken = f'/products/{first.slug}/'
        first.slug = 'floor-lamp'
        first.save()
        self.assertTrue(Redirect.objects.filter(from_path=taken).exists())
        second = duplicate_product(self.product)
        self.assertEqual(f'/products/{second.slug}/', taken)
        self.assertFalse(Redirect.objects.filter(from_path=taken).exists())
