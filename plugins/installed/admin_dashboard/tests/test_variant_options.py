"""The "Variants from options" page."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from djmoney.money import Money

from plugins.installed.admin_dashboard.tests.test_product_form_roundtrip import browser_form_data
from plugins.installed.catalog.models import Product
from plugins.installed.inventory.models import StockLevel


class VariantOptionsPageTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Shirt', slug='shirt', sku='SHIRT', price=Money(20, 'EUR'), status='active'
        )
        self.url = reverse('admin_dashboard:variant_options', args=[self.product.pk])
        self.editor = reverse('admin_dashboard:product_edit', args=[self.product.pk])
        User = get_user_model()
        self.staff = User.objects.create_user(
            username='staff', email='staff@example.com', password='x-Pass-123', is_staff=True
        )
        self.shopper = User.objects.create_user(
            username='buyer', email='c@example.com', password='x-Pass-123'
        )
        self.client.force_login(self.staff)

    def form(self):
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        return browser_form_data(page.content.decode(), 'variant-options-form')

    def test_the_editor_offers_it(self):
        self.assertContains(self.client.get(self.editor), self.url)

    def test_it_makes_the_variants(self):
        data = self.form()
        self.assertEqual(data['price'], ['20.00'])
        data['option_name'] = ['Size', 'Volume', '']
        data['option_values'] = ['S, M', '0,5 l; 1,5 l', '']
        data['stock'] = ['3']
        self.assertRedirects(self.client.post(self.url, data), self.editor)
        self.assertEqual(
            sorted(self.product.variants.values_list('name', flat=True)),
            ['M / 0,5 l', 'M / 1,5 l', 'S / 0,5 l', 'S / 1,5 l'],
        )
        self.assertEqual(StockLevel.objects.filter(quantity=3).count(), 4)
        self.assertContains(self.client.get(self.editor), 'S / 0,5 l')

    def test_posted_back_untouched_it_makes_nothing_more(self):
        for values in ('S, M', '0,5 l;'):
            self.product.variants.all().delete()
            data = self.form()
            data['option_name'], data['option_values'] = ['Size', '', ''], [values, '', '']
            self.client.post(self.url, data)
            made = self.product.variants.count()
            self.client.post(self.url, self.form())
            self.assertEqual(self.product.variants.count(), made)

    def test_a_refusal_keeps_what_was_typed(self):
        data = self.form()
        data['option_name'] = ['Size', 'Size', '']
        data['option_values'] = ['S', 'M', '']
        data['price'] = ['12']
        page = self.client.post(self.url, data)
        self.assertContains(page, 'Size is there twice')
        self.assertContains(page, 'value="12"')
        data['price'] = ['cheap']
        self.assertContains(self.client.post(self.url, data), 'as numbers')
        self.assertFalse(self.product.variants.exists())

    def test_only_staff(self):
        data = {'option_name': ['Size'], 'option_values': ['S']}
        self.client.force_login(self.shopper)
        self.client.post(self.url, data)
        self.client.logout()
        self.client.post(self.url, data)
        self.assertFalse(self.product.variants.exists())
