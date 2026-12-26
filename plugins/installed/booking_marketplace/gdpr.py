"""booking_marketplace's slice of the GDPR export and erasure."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'Booking', 'Enquiry', 'StayBooking', 'StayEnquiry', 'ServiceReview'}


def _rows(customer):
    from plugins.installed.booking_marketplace import models as m  # noqa: PLC0415

    return {
        'bookings': theirs(m.Booking.objects.all(), customer, email='customer_email'),
        'enquiries': theirs(m.Enquiry.objects.all(), customer, email='email'),
        'stays': theirs(m.StayBooking.objects.all(), customer, email='customer_email'),
        'stay_enquiries': theirs(m.StayEnquiry.objects.all(), customer, email='email'),
        'reviews': m.ServiceReview.objects.filter(customer=customer),
    }


def on_customer_export(value, customer=None, **kwargs):
    rows = _rows(customer)
    who = ('customer_name', 'customer_email', 'customer_phone', 'status', 'notes', 'created_at')
    asked = ('name', 'email', 'phone', 'message', 'status', 'created_at')
    value['bookings.json'] = {
        'bookings': list(rows['bookings'].values('service__name', *who)),
        'enquiries': list(rows['enquiries'].values('service__name', *asked)),
        'stays': list(rows['stays'].values('property__name', 'check_in', 'check_out', *who)),
        'stay_enquiries': list(rows['stay_enquiries'].values('property__name', *asked)),
        'reviews': list(
            rows['reviews'].values(
                'service__name', 'author_name', 'rating', 'title', 'body', 'created_at'
            )
        ),
    }
    return value


def on_erasure_blockers(value, customer=None, **kwargs):
    """A host must know who is coming."""
    from django.utils import timezone  # noqa: PLC0415

    rows, today = _rows(customer), timezone.localdate()
    live = {'status__in': ('pending', 'confirmed')}
    for booking in rows['bookings'].filter(booking_date__gte=today, **live):
        value.append(f'you have a booking on {booking.booking_date:%d.%m.%Y}')
    for stay in rows['stays'].filter(check_out__gte=today, **live):
        value.append(f'you have a stay from {stay.check_in:%d.%m.%Y}')
    return value


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """Bookings stay for the accounts, like orders, without the person."""
    rows = _rows(customer)
    who = {
        'customer_name': 'Deleted user',
        'customer_email': sentinel_email,
        'customer_phone': '',
        'notes': '',
    }
    rows['bookings'].update(**who, metadata=None)
    rows['stays'].update(**who)
    asked = {'name': 'Deleted user', 'email': sentinel_email, 'phone': '', 'message': ''}
    rows['enquiries'].update(**asked)
    rows['stay_enquiries'].update(**asked)
    rows['reviews'].update(author_name='Deleted user', title='')
