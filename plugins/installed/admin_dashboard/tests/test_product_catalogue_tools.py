"""The product pages' duplicate, bulk edit and publish date."""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from djmoney.money import Money

from plugins.installed.admin_dashboard.tests.test_product_form_roundtrip import browser_form_data
from plugins.installed.catalog.models import Category, Product


class _Case(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Lamp', slug='lamp', sku='LAMP', price=Money(10, 'EUR'), status='draft'
        )
        self.staff = get_user_model().objects.create_user(
            username='staff', email='staff@example.com', password='x-Pass-123', is_staff=True
        )
        self.client.force_login(self.staff)

    def _shopper(self):
        self.client.force_login(
            get_user_model().objects.create_user(
                username='buyer', email='c@example.com', password='x-Pass-123'
            )
        )


class DuplicateViewTests(_Case):
    def setUp(self):
        super().setUp()
        self.url = reverse('admin_dashboard:product_duplicate', args=[self.product.pk])

    def test_it_opens_the_copy(self):
        self.assertContains(
            self.client.get(reverse('admin_dashboard:product_edit', args=[self.product.pk])),
            self.url,
        )
        response = self.client.post(self.url)
        copy = Product.objects.exclude(pk=self.product.pk).get()
        self.assertRedirects(response, reverse('admin_dashboard:product_edit', args=[copy.pk]))

    def test_a_get_copies_nothing(self):
        self.client.get(self.url)
        self.assertEqual(Product.objects.count(), 1)

    def test_only_staff(self):
        self._shopper()
        self.client.post(self.url)
        self.client.logout()
        self.client.post(self.url)
        self.assertEqual(Product.objects.count(), 1)


class BulkEditViewTests(_Case):
    url = '/dashboard/products/bulk-edit/'

    def _page(self):
        response = self.client.post(self.url, {'ids': [str(self.product.pk)]})
        self.assertContains(response, 'Lamp')
        return browser_form_data(response.content.decode(), 'bulk-edit-form')

    def test_the_list_offers_it(self):
        self.assertContains(self.client.get('/dashboard/products/'), self.url)

    def test_the_page_changes_the_selected_products(self):
        category = Category.objects.create(name='Tools', slug='tools')
        data = self._page()
        data.update(price_percent=['10'], add_tags=['new, led'], category=[str(category.pk)])
        self.assertRedirects(self.client.post(self.url, data), '/dashboard/products/')
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Money(11, 'EUR'))
        self.assertEqual(sorted(self.product.tags.names()), ['led', 'new'])
        self.assertEqual(self.product.category, category)

    def test_a_second_click_does_not_raise_the_price_again(self):
        data = self._page() | {'price_percent': ['10']}
        self.client.post(self.url, data)
        again = self.client.post(self.url, data, follow=True)
        self.assertContains(again, 'your change was made once')
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Money(11, 'EUR'))

    def test_a_mistake_keeps_the_page_and_what_was_typed(self):
        data = self._page() | {'price_percent': ['-100'], 'add_tags': ['led']}
        response = self.client.post(self.url, data)
        self.assertContains(response, 'led')
        # The corrected form still works: a refusal uses nothing up.
        again = browser_form_data(response.content.decode(), 'bulk-edit-form')
        self.client.post(self.url, again | {'price_percent': ['-10']})
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Money(9, 'EUR'))

    def test_a_decimal_comma_is_read(self):
        self.client.post(self.url, self._page() | {'price_percent': ['12,5']})
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Money('11.25', 'EUR'))

    def test_only_staff(self):
        data = self._page() | {'price_percent': ['10']}
        self._shopper()
        self.client.post(self.url, data)
        self.product.refresh_from_db()
        self.assertEqual(self.product.price, Money(10, 'EUR'))


class PublishDateTests(_Case):
    def setUp(self):
        from core.models import StoreSettings

        super().setUp()
        StoreSettings.objects.create(timezone='Europe/Belgrade')
        self.url = reverse('admin_dashboard:product_edit', args=[self.product.pk])

    def _form(self):
        return browser_form_data(self.client.get(self.url).content.decode(), 'product-form')

    def test_the_date_is_on_the_stores_clock_and_survives_a_save(self):
        self.client.post(self.url, self._form() | {'publish_at': ['2031-01-10T10:00']})
        self.product.refresh_from_db()
        self.assertEqual(self.product.publish_at.isoformat(), '2031-01-10T09:00:00+00:00')
        data = self._form()
        self.assertEqual(data['publish_at'], ['2031-01-10T10:00'])
        self.client.post(self.url, data)
        self.product.refresh_from_db()
        self.assertEqual(self.product.publish_at.isoformat(), '2031-01-10T09:00:00+00:00')
        self.assertContains(self.client.get('/dashboard/products/'), '10 Jan 2031, 10:00')

    def test_a_past_date_is_refused(self):
        response = self.client.post(self.url, self._form() | {'publish_at': ['2001-01-10T10:00']})
        self.assertContains(response, 'already passed')
        self.product.refresh_from_db()
        self.assertIsNone(self.product.publish_at)

    def test_a_date_that_passed_while_the_page_was_open_does_not_block_the_save(self):
        self.product.publish_at = (timezone.now() - timedelta(minutes=1)).replace(
            second=0, microsecond=0
        )
        self.product.save()
        self.client.post(self.url, self._form() | {'name': ['Lamp 2']})
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Lamp 2')

    def test_a_post_without_the_field_keeps_the_date(self):
        self.client.post(self.url, self._form() | {'publish_at': ['2031-01-10T10:00']})
        data = self._form()
        data.pop('publish_at')
        self.client.post(self.url, data)
        self.product.refresh_from_db()
        self.assertIsNotNone(self.product.publish_at)


class BlankSkuTests(_Case):
    def test_two_products_without_a_sku(self):
        for name in ('One', 'Two'):
            response = self.client.post(
                '/dashboard/products/new/',
                {'name': name, 'status': 'draft', 'product_type': 'simple', 'price': '5'},
            )
            self.assertEqual(response.status_code, 302, name)
        skus = set(Product.objects.values_list('sku', flat=True))
        self.assertEqual(len(skus), 3)

    def test_a_long_name_whose_sku_is_taken(self):
        Product.objects.create(name='x', slug='x', sku='A' * 100, price=Money(1, 'EUR'))
        response = self.client.post(
            '/dashboard/products/new/',
            {'name': 'a' * 150, 'status': 'draft', 'product_type': 'simple', 'price': '5'},
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Product.objects.get(name='a' * 150).sku, 'A' * 98 + '-2')
