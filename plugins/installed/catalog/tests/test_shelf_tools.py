"""Linda keeps categories and collections (v0.212.0)."""

from __future__ import annotations

import io

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase
from PIL import Image

from morpheus.core import ToolError
from plugins.installed.agent_core.tools.catalog import create_category_tool, update_category_tool
from plugins.installed.catalog import collection_tools as t
from plugins.installed.catalog.models import Category, Collection, Product


def _picture(name):
    out = io.BytesIO()
    Image.new('RGB', (4, 4)).save(out, 'PNG')
    return default_storage.url(default_storage.save(name, ContentFile(out.getvalue())))


class CollectionToolTests(TestCase):
    def setUp(self):
        self.one = Product.objects.create(name='One', slug='one', sku='ONE-1', price=5)
        self.two = Product.objects.create(name='Two', slug='two', sku='TWO-2', price=5)

    def test_create_change_and_delete(self):
        out = t.collections_create_tool.handler(name='Zinnia', add_products=['one-1', 'two']).output
        self.assertEqual((out['slug'], out['products']), ('zinnia', 2))
        out = t.collections_update_tool.handler(
            slug='zinnia', remove_products=['two'], is_featured=True, new_slug='zinnias'
        ).output
        self.assertEqual((out['slug'], out['products'], out['is_featured']), ('zinnias', 1, True))
        t.collections_delete_tool.handler(slug='zinnias')
        self.assertFalse(Collection.objects.exists())
        self.assertEqual(Product.objects.count(), 2)

    def test_a_taken_name_gets_its_own_address(self):
        for _ in range(2):
            t.collections_create_tool.handler(name='Zinnia')
        self.assertEqual(
            set(Collection.objects.values_list('slug', flat=True)), {'zinnia', 'zinnia-2'}
        )

    def test_refused_and_nothing_saved(self):
        t.collections_create_tool.handler(name='Zinnia')
        t.collections_create_tool.handler(name='Aster')
        for bad in (
            {'add_products': ['nope']},
            {'new_slug': 'aster'},
            {'new_slug': 'not a slug'},
            {'image': 'https://example.com/elsewhere.png'},
        ):
            with self.assertRaises(ToolError, msg=bad):
                t.collections_update_tool.handler(slug='zinnia', **bad)
        self.assertTrue(Collection.objects.filter(slug='zinnia').exists())

    def test_picture_from_media_is_copied(self):
        url = _picture('media-library/zinnia.png')
        t.collections_create_tool.handler(name='Zinnia', image=url)
        row = Collection.objects.get()
        self.assertTrue(row.image)
        self.assertNotIn('media-library', row.image.name)
        text = default_storage.url(default_storage.save('media-library/x.png', ContentFile(b'no')))
        with self.assertRaises(ToolError):
            t.collections_update_tool.handler(slug='zinnia', image=text)
        t.collections_update_tool.handler(slug='zinnia', image='')
        self.assertFalse(Collection.objects.get().image)


class CollectionInUseTests(TestCase):
    def test_a_collection_that_limits_a_coupon_stays(self):
        from plugins.installed.marketing.models import Coupon

        t.collections_create_tool.handler(name='Zinnia')
        coupon = Coupon.objects.create(code='Z', name='Z', discount_value=5)
        coupon.applicable_collections.set(Collection.objects.all())
        with self.assertRaisesMessage(ToolError, 'whole shop'):
            t.collections_delete_tool.handler(slug='zinnia')
        self.assertTrue(Collection.objects.exists())


class CategoryToolTests(TestCase):
    def test_hide_and_never_under_itself(self):
        create_category_tool.handler(name='Parent', sort_order=3)
        create_category_tool.handler(name='Child', parent_slug='parent')
        update_category_tool.handler(slug='child', is_active=False)
        self.assertFalse(Category.objects.get(slug='child').is_active)
        self.assertEqual(Category.objects.get(slug='parent').sort_order, 3)
        with self.assertRaises(ToolError):
            update_category_tool.handler(slug='parent', parent_slug='child')
