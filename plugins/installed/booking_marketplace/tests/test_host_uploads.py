"""A host's photo upload is stored only when it is a photo (v0.238.6)."""

from __future__ import annotations

import io

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, TestCase
from PIL import Image

from plugins.installed.booking_marketplace import host, uploads
from plugins.installed.booking_marketplace.models import BookableService


def _png(name='photo.png'):
    data = io.BytesIO()
    Image.new('RGB', (4, 4), 'red').save(data, 'PNG')
    return SimpleUploadedFile(name, data.getvalue(), content_type='image/png')


def _page(name='photo.png', content_type='image/png'):
    return SimpleUploadedFile(name, b'<html><script>1</script></html>', content_type=content_type)


class PhotoCheckTests(TestCase):
    def test_a_photo_passes(self):
        self.assertEqual(uploads.photo_problem(_png()), '')

    def test_a_page_named_like_a_photo_is_refused(self):
        self.assertTrue(uploads.photo_problem(_page()))

    def test_a_drawing_with_markup_is_refused(self):
        svg = SimpleUploadedFile('a.svg', b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        self.assertTrue(uploads.photo_problem(svg))

    def test_a_photo_under_another_name_is_refused(self):
        self.assertTrue(uploads.photo_problem(_png('photo.html')))

    def test_a_file_too_big_is_refused(self):
        big = _png()
        big.size = uploads.MAX_BYTES + 1
        self.assertTrue(uploads.photo_problem(big))


class HostFormUploadTests(TestCase):
    def setUp(self):
        from plugins.installed.catalog.models import Vendor

        U = get_user_model()
        self.user = U.objects.create(**{U.USERNAME_FIELD: 'host-up@x.io'})
        Vendor.objects.create(name='V', slug='v-up', is_active=True, owner=self.user)

    def _save(self, **files):
        data = {'name': 'Kayak', 'listing_kind': 'experience', 'price': '50', 'is_active': 'on'}
        request = RequestFactory().post('/bookings/host/new/', {**data, **files})
        SessionMiddleware(lambda r: None).process_request(request)
        MessageMiddleware(lambda r: None).process_request(request)
        request.user = self.user
        host.host_service_form(request)
        return BookableService.objects.get(name='Kayak'), request

    def test_a_page_sent_as_the_cover_is_not_stored(self):
        service, request = self._save(image=_page())
        self.assertFalse(service.image)
        self.assertTrue(any('photo.png' in str(m) for m in get_messages(request)))

    def test_a_page_sent_to_the_gallery_is_not_stored(self):
        service, _request = self._save(gallery=[_png('one.png'), _page('two.png')])
        self.assertEqual(service.images.count(), 1)

    def test_a_photo_is_stored(self):
        service, _request = self._save(image=_png())
        self.assertTrue(service.image)
