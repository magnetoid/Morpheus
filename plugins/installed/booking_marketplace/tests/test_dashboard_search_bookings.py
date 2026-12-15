"""Bookings, enquiries and the travel guide in the dashboard's search (v0.221.0)."""

from __future__ import annotations

from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.booking_marketplace.models import (
    BookableService,
    Booking,
    Enquiry,
    Place,
    Property,
    StayEnquiry,
)
from plugins.installed.catalog.models import Vendor


class BookingSearchTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_superuser(
            username='finder', email='finder@example.com', password='x'
        )
        self.client.force_login(user)
        self.service = BookableService.objects.create(
            vendor=Vendor.objects.create(name='Host', slug='host'),
            name='Kayak trip',
            slug='kayak-trip',
            price=Money(40, 'EUR'),
        )
        self.base = '/dashboard/apps/booking_marketplace'

    def urls(self, q, section):
        hits = self.client.get('/dashboard/palette/search/', {'q': q}).json()['hits']
        return [h['url'] for h in hits if h['section'] == section]

    def test_a_booking(self):
        for name in ('Zorana Quill', 'Other Guest'):
            b = Booking.objects.create(
                service=self.service,
                customer_name=name,
                customer_email='g@example.com',
                booking_date=date(2027, 6, 1),
                guests=2,
                subtotal=Money(40, 'EUR'),
                total_price=Money(40, 'EUR'),
            )
            if name.startswith('Zor'):
                wanted = b
        url = f'{self.base}/bookings/?only={wanted.pk}'
        self.assertIn(url, self.urls('zorana quill', 'Bookings'))
        page = self.client.get(url)
        self.assertContains(page, 'Zorana Quill')
        self.assertNotContains(page, 'Other Guest')

    def test_an_enquiry_of_either_kind_is_shown_alone(self):
        hotel = Property.objects.create(vendor=self.service.vendor, name='Hotel Z', slug='hotel-z')
        trip = Enquiry.objects.create(
            service=self.service, name='Ana Trip', email='a@example.com', status='closed'
        )
        stay = StayEnquiry.objects.create(
            property=hotel, name='Bo Stay', email='b@example.com', message='Is the zebrafinch loud?'
        )
        for row, q, shown, hidden in (
            (trip, 'ana trip', 'Ana Trip', 'Bo Stay'),
            (stay, 'zebrafinch', 'Bo Stay', 'Ana Trip'),
        ):
            url = f'{self.base}/enquiries/?status=all&only={row.pk}'
            self.assertIn(url, self.urls(q, 'Bookings'))
            page = self.client.get(url)
            self.assertContains(page, shown)
            self.assertNotContains(page, hidden)

    def test_a_place_opens_the_shops_page(self):
        Place.objects.create(name='Žabljak', slug='zabljak')
        self.assertIn('/places/zabljak/', self.urls('zabljak', 'Travel guide'))
