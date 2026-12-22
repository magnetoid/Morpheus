"""Where a merchant and a shopper meet a bundle (v0.232.0): the editor's card, the
product page's "In this bundle" block and Linda's two tools."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.http import QueryDict
from django.template.loader import render_to_string
from django.test import TestCase

from morpheus.core import ToolError
from plugins.installed.catalog import bundles
from plugins.installed.catalog.agent_tools import products_bundle_tool, products_set_bundle_tool
from plugins.installed.catalog.models import Product
from plugins.registry import app_registry


def _product(slug, **kw):
    kw.setdefault('status', 'active')
    return Product.objects.create(name=slug.title(), slug=slug, sku=slug.upper(), price=10, **kw)


class BundleSurfaceTests(TestCase):
    def setUp(self):
        self.kit = _product('kit', product_type='bundle')
        self.lamp = _product('lamp')
        self.bulb = _product('bulb', status='draft')

    def test_the_page_lists_what_is_inside_and_links_what_is_on_sale(self):
        bundles.set_components(self.kit, [{'code': 'LAMP', 'quantity': 2}, {'code': 'BULB'}])
        html = render_to_string(
            'catalog/blocks/bundle_contents.html',
            {'product': {'id': str(self.kit.pk), 'productType': 'bundle'}},
        )
        self.assertIn('In this bundle', html)
        self.assertIn('2 × <a href="/products/lamp/">Lamp</a>', html)
        self.assertIn('1 × Bulb', html)  # a draft is named, never linked
        self.assertNotIn('/products/bulb/', html)

    def test_anything_but_a_bundle_shows_nothing(self):
        html = render_to_string(
            'catalog/blocks/bundle_contents.html',
            {'product': {'id': str(self.lamp.pk), 'productType': 'simple'}},
        )
        self.assertNotIn('In this bundle', html)

    def test_the_editor_card_saves_its_rows(self):
        app = app_registry.get('catalog')
        post = QueryDict(mutable=True)
        post.update({'bundle_card': '1'})
        post.setlist('bundle_code', ['LAMP', '', 'bulb'])
        post.setlist('bundle_qty', ['3', '1', '2'])
        app.on_product_form_saved(product=self.kit, post=post)
        self.assertEqual(
            [(r.product, r.quantity) for r in bundles.components(self.kit)],
            [(self.lamp, 3), (self.bulb, 2)],
        )

    def test_the_card_leaves_a_product_that_is_no_bundle_alone(self):
        app = app_registry.get('catalog')
        post = QueryDict(mutable=True)
        post.update({'bundle_card': '1', 'bundle_code': 'BULB', 'bundle_qty': '1'})
        app.on_product_form_saved(product=self.lamp, post=post)  # no error, no rows
        self.assertEqual(bundles.components(self.lamp), [])

    def test_the_editor_shows_the_card_with_the_contents(self):
        bundles.set_components(self.kit, [{'code': 'LAMP', 'quantity': 2}])
        staff = get_user_model().objects.create_user(
            username='s', email='s@example.com', password='x', is_staff=True, is_superuser=True
        )
        self.client.force_login(staff)
        html = self.client.get(f'/dashboard/products/{self.kit.pk}/').content.decode()
        self.assertIn('data-bundle-card', html)
        self.assertIn('value="LAMP"', html)

    def test_linda_reads_and_sets_a_bundle(self):
        result = products_set_bundle_tool.invoke(
            {'sku': 'KIT', 'components': [{'code': 'lamp', 'quantity': 2}]}
        )
        self.assertEqual(result.output['components'][0]['quantity'], 2)
        self.assertEqual(
            products_bundle_tool.invoke({'slug': 'kit'}).output['components'][0]['sku'], 'LAMP'
        )
        with self.assertRaises(ToolError):
            products_set_bundle_tool.invoke({'sku': 'LAMP', 'components': [{'code': 'KIT'}]})
