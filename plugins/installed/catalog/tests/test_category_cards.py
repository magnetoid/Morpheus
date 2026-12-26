"""A theme's category cards: only categories with something on sale, each with a picture."""

from __future__ import annotations

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Category, Product, ProductImage
from plugins.installed.catalog.templatetags.catalog_lines import category_cards

GIF = (
    b'GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00'
    b'\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
)


class CategoryCardsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.mats = Category.objects.create(name='Mats', slug='mats', description='Flat ones.')
        self.small = Category.objects.create(name='Small mats', slug='small-mats', parent=self.mats)
        Category.objects.create(name='Empty', slug='empty')
        self.pad = Product.objects.create(
            name='Pad',
            slug='pad',
            sku='PAD',
            status='active',
            price=Money(1, 'USD'),
            category=self.small,
        )
        Product.objects.create(
            name='Draft mat', slug='draft-mat', sku='DM', status='draft', price=Money(1, 'USD'),
            category=self.mats,
        )  # fmt: skip

    def test_a_card_counts_what_is_on_sale_in_the_category_and_below_it(self):
        cards = category_cards([{'slug': 'empty'}, {'slug': 'mats'}, {'slug': 'gone'}])
        self.assertEqual([c['slug'] for c in cards], ['mats'])
        card = cards[0]
        self.assertEqual(
            (card['count'], card['examples'], card['url']), (1, ['Pad'], '/category/mats/')
        )
        self.assertEqual((card['description'], card['image']), ('Flat ones.', ''))

    def test_the_picture_is_a_products_until_the_category_has_its_own(self):
        photo = ProductImage.objects.create(
            product=self.pad, image=SimpleUploadedFile('pad.gif', GIF), is_primary=True
        )
        self.addCleanup(photo.image.delete, save=False)
        self.assertEqual(category_cards([self.mats])[0]['image'], photo.image.url)
        self.mats.image = SimpleUploadedFile('mats.gif', GIF)
        self.mats.save()
        self.addCleanup(self.mats.image.delete, save=False)
        cache.clear()
        self.assertEqual(category_cards([self.mats])[0]['image'], self.mats.image.url)
