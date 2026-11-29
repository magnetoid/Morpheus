"""The merchant uploads the store's logo, symbol and browser icon (v0.202.0).

``StoreSettings.logo`` and ``favicon`` could be filled only through Django's
admin, which a live store does not mount, so no merchant could set either.
Settings → General now has "Logo and icons", drawn with the dashboard's one
uploader; the same form's X used to be ignored, so an image could be replaced
and never removed.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import StoreSettings
from core.tests.test_brand import SVG, ico, png

_BASE = {'_form': 'core', 'store_name': 'Tiny Shop', 'primary_currency': 'USD', 'country': 'US'}


class BrandSettingsTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username='owner', email='owner@example.com', password='x'
        )
        self.client.force_login(user)
        self.url = reverse('admin_dashboard:settings_category', kwargs={'category': 'general'})

    def _save(self, **extra):
        return self.client.post(self.url, {**_BASE, **extra})

    def _row(self) -> StoreSettings:
        return StoreSettings.objects.first()

    def test_the_page_offers_the_three_images_through_the_uploader(self):
        html = self.client.get(self.url).content.decode()
        self.assertIn('Logo and icons', html)
        for name in ('logo', 'symbol', 'favicon'):
            self.assertRegex(html, rf'<input type="file" name="{name}"[^>]*data-file-input')
            self.assertIn(f'name="{name}-clear"', html)
        # The two images that were bare file inputs use it too.
        self.assertRegex(
            html, r'<input type="file" name="default_social_image"[^>]*data-file-input'
        )
        self.assertIn('multipart/form-data', html)

    def test_the_images_are_saved_and_shown_as_current(self):
        response = self._save(
            logo=SimpleUploadedFile('logo.svg', SVG, content_type='image/svg+xml'),
            symbol=SimpleUploadedFile('mark.png', png(), content_type='image/png'),
            favicon=SimpleUploadedFile('tab.ico', ico(), content_type='image/x-icon'),
        )
        self.assertIn(response.status_code, (302, 303))
        row = self._row()
        self.assertTrue(row.logo.name.endswith('.svg'))
        self.assertTrue(row.symbol.name.endswith('.png'))
        self.assertTrue(row.favicon.name.endswith('.ico'))

        html = self.client.get(self.url).content.decode()
        self.assertIn(f'src="{row.logo.url}"', html)
        self.assertIn(f'src="{row.symbol.url}"', html)

    def test_saving_other_settings_keeps_the_images(self):
        self._save(symbol=SimpleUploadedFile('mark.png', png(), content_type='image/png'))
        kept = self._row().symbol.name

        self._save(store_name='Renamed Shop')

        row = self._row()
        self.assertEqual((row.store_name, row.symbol.name), ('Renamed Shop', kept))

    def test_the_x_takes_an_image_off(self):
        self._save(logo=SimpleUploadedFile('logo.png', png((300, 80)), content_type='image/png'))
        self.assertTrue(self._row().logo)

        self._save(**{'logo-clear': 'on'})

        self.assertFalse(self._row().logo)

    def test_a_replaced_image_keeps_its_file_and_gets_a_name_of_its_own(self):
        from django.core.files.storage import default_storage

        self._save(logo=SimpleUploadedFile('logo.png', png((300, 80)), content_type='image/png'))
        first = self._row().logo.name
        self._save(logo=SimpleUploadedFile('logo.png', png((200, 60)), content_type='image/png'))
        second = self._row().logo.name

        # Emails already sent show the first by its address, and a freed name
        # would be reused while every cache still held the old picture.
        self.assertNotEqual(first, second)
        self.assertTrue(default_storage.exists(first))

    def test_an_svg_with_a_script_is_refused_and_nothing_is_saved(self):
        bad = SVG.replace(b'<rect', b'<script>alert(1)</script><rect')
        response = self.client.post(
            self.url,
            {**_BASE, 'logo': SimpleUploadedFile('logo.svg', bad, content_type='image/svg+xml')},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('plain SVG', response.json()['errors']['logo'][0]['message'])
        row = self._row()
        self.assertFalse(row and row.logo)

    def test_a_file_that_is_not_an_image_is_refused(self):
        response = self.client.post(
            self.url,
            {
                **_BASE,
                'symbol': SimpleUploadedFile('mark.png', b'<html>', content_type='image/png'),
            },
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('symbol', response.json()['errors'])

    def test_staff_without_a_seat_at_settings_cannot_post_it(self):
        self.client.logout()
        response = self._save(
            logo=SimpleUploadedFile('logo.png', png((300, 80)), content_type='image/png')
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self._row() and self._row().logo)
