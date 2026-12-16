"""A product's size, country of origin and HS code: one reading for every door."""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.catalog.services import PublishError
from plugins.installed.catalog.services.products import update_product
from plugins.installed.catalog.shipping_details import ShippingDetailError, clean


class CleanTests(TestCase):
    def test_values_are_read_as_people_write_them(self):
        self.assertEqual(clean('hs_code', ' 4901.99 00 '), '49019900')
        self.assertEqual(clean('origin_country', 'uk'), 'GB')
        self.assertEqual(clean('length', '21,5'), Decimal('21.5'))
        self.assertIsNone(clean('length', ''))
        self.assertEqual(clean('hs_code', None), '')
        self.assertEqual(clean('size_unit', 'IN'), 'in')
        self.assertEqual(clean('size_unit', ''), 'cm')

    def test_what_is_no_value_is_refused(self):
        for field, value in (
            ('hs_code', '4901'),
            ('hs_code', 'books'),
            ('hs_code', '1234567890123'),
            ('origin_country', 'Narnia'),
            ('origin_country', 'ZZ'),
            ('length', '-1'),
            ('length', '0'),
            ('length', 'NaN'),
            ('length', '1000000'),
            ('size_unit', 'feet'),
        ):
            with self.assertRaises(ShippingDetailError, msg=f'{field}={value}'):
                clean(field, value)


class DoorTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Book', slug='book', sku='BK', price=Money(9, 'EUR'), status='active'
        )

    def _staff(self):
        self.client.force_login(
            get_user_model().objects.create_superuser(
                username='boss', email='boss@example.com', password='x-Pass-123'
            )
        )

    def _post(self, **extra):
        return self.client.post(
            f'/dashboard/products/{self.product.pk}/',
            {
                'name': 'Book',
                'sku': 'BK',
                'status': 'active',
                'product_type': 'simple',
                'price': '9',
                'weight_unit': 'kg',
                'requires_shipping': 'on',
                **extra,
            },
        )

    def test_the_service_writes_them(self):
        update_product(
            slug='book', length='20', width='13', height='2', hs_code='4901.99', origin_country='rs'
        )
        self.product.refresh_from_db()
        self.assertEqual(
            (self.product.length, self.product.hs_code, self.product.origin_country),
            (Decimal('20'), '490199', 'RS'),
        )
        with self.assertRaisesMessage(PublishError, 'HS code'):
            update_product(slug='book', hs_code='x')

    def test_the_editor_saves_them_and_a_form_without_them_keeps_them(self):
        self._staff()
        self._post(
            length='20',
            width='13',
            height='2',
            size_unit='in',
            hs_code='4901 99',
            origin_country='ME',
        )
        self.product.refresh_from_db()
        self.assertEqual(self.product.size_unit, 'in')
        self.assertEqual(self.product.hs_code, '490199')
        page = self.client.get(f'/dashboard/products/{self.product.pk}/')
        self.assertContains(page, 'name="hs_code"', count=1)
        self.assertContains(page, '<option value="ME" selected>')
        self._post()
        self.product.refresh_from_db()
        self.assertEqual((self.product.length, self.product.origin_country), (Decimal('20'), 'ME'))
        self._post(length='', width='', height='', size_unit='cm', hs_code='', origin_country='')
        self.product.refresh_from_db()
        self.assertEqual((self.product.length, self.product.hs_code), (None, ''))

    def test_the_editor_says_what_is_wrong(self):
        self._staff()
        response = self._post(hs_code='49')
        self.assertContains(response, 'HS code', status_code=response.status_code)
        self.product.refresh_from_db()
        self.assertEqual(self.product.hs_code, '')

    def test_a_variant_has_its_own_size(self):
        from plugins.installed.admin_dashboard.forms.products import VariantForm

        variant = ProductVariant.objects.create(
            product=self.product, name='Hardback', sku='BK-H', length=Decimal('24')
        )
        base = {'name': 'Hardback', 'sku': 'BK-H', 'variant_type': 'physical'}
        form = VariantForm({**base, 'length': '25', 'width': '16', 'height': '3'}, instance=variant)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        variant.refresh_from_db()
        self.assertEqual(variant.length, Decimal('25'))
        form = VariantForm(base, instance=variant)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        variant.refresh_from_db()
        self.assertEqual(variant.length, Decimal('25'))

    def test_lindas_tools_take_them(self):
        from core.agents.registry import agent_registry

        for name in ('catalog.create_product', 'catalog.update_product'):
            properties = agent_registry.get_tool(name).schema['properties']
            for field in ('length', 'width', 'height', 'size_unit', 'origin_country', 'hs_code'):
                self.assertIn(field, properties, name)
