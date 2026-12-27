"""Booking marketplace — dashboard page (bookings overview)."""

from __future__ import annotations

from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render

from core.authz import enforce, require_capability
from plugins import dashboard_search as ds
from plugins.installed.booking_marketplace.models import BookableService, Booking


@staff_member_required
@require_capability('orders.read')
def bookings_list(request):
    rows = Booking.objects.select_related('service', 'service__vendor').order_by(
        '-booking_date', '-created_at'
    )
    waiting = request.GET.get('waiting') == '1'
    if waiting:
        rows = _to_confirm(rows)
    bookings = ds.only(request, rows)[:100]
    return render(
        request,
        'booking_marketplace/dashboard/bookings.html',
        {
            'bookings': bookings,
            'waiting': waiting,
            'service_count': BookableService.objects.count(),
            'pending_count': Booking.objects.filter(status='pending').count(),
        },
    )


def _to_confirm(qs):
    """Bookings nobody has confirmed whose day has not passed."""
    from core.utils.site import store_today

    return qs.filter(status='pending', booking_date__gte=store_today())


def on_today(value, **kwargs):
    """DASHBOARD_TODAY: bookings to confirm and enquiries nobody has answered."""
    from core.today import item, plural
    from plugins.installed.booking_marketplace.models import Enquiry, StayEnquiry

    n = _to_confirm(Booking.objects.all()).count()
    value.append(
        item(
            'bookings.to_confirm',
            plural(n, 'booking to confirm', 'bookings to confirm'),
            n,
            '/dashboard/apps/booking_marketplace/bookings/?waiting=1',
            capability='orders.read',
            tone='warn',
            icon='calendar-check',
        )
    )
    n = sum(m.objects.filter(status='new').count() for m in (Enquiry, StayEnquiry))
    value.append(
        item(
            'bookings.enquiries',
            plural(n, 'enquiry to answer', 'enquiries to answer'),
            n,
            '/dashboard/apps/booking_marketplace/enquiries/?status=new',
            capability='orders.read',
            tone='warn',
            icon='inbox',
        )
    )
    return value


# ── Enquiry inbox (experiences + stays) ──────────────────────────────────────
#
# While the marketplace is enquiry-only every lead is an Enquiry or a
# StayEnquiry, and listings have no owner accounts, so this page is the only
# place the operator sees them: 25 sat at 'new' for two months, seen by nobody.

ENQUIRY_STATUSES = ('new', 'contacted', 'closed')


def _enquiry_row(e) -> dict:
    when = ''
    if e.preferred_date:
        when = f'{e.preferred_date:%a %d %b %Y}' + (f' · {e.time_slot}' if e.time_slot else '')
    return {
        'kind': 'experience',
        'id': e.pk,
        'created_at': e.created_at,
        'listing': e.service.name if e.service_id else '—',
        'name': e.name,
        'email': e.email,
        'phone': e.phone,
        'when': when,
        'party': f'{e.guests} guest{"s" if e.guests != 1 else ""}' if e.guests else '',
        'message': e.message,
        'status': e.status,
        'reply_subject': f'Your enquiry about {e.service.name if e.service_id else "your booking"}',
    }


def _stay_enquiry_row(e) -> dict:
    when = ''
    if e.check_in:
        when = f'{e.check_in:%a %d %b}' + (f' → {e.check_out:%a %d %b %Y}' if e.check_out else '')
    listing = e.property.name if e.property_id else '—'
    if e.room_type_id:
        listing = f'{listing} · {e.room_type.name}'
    party = ' · '.join(
        p
        for p in (
            f'{e.rooms} room{"s" if e.rooms != 1 else ""}' if e.rooms else '',
            f'{e.adults} adult{"s" if e.adults != 1 else ""}' if e.adults else '',
            f'{e.children} child{"ren" if e.children != 1 else ""}' if e.children else '',
        )
        if p
    )
    return {
        'kind': 'stay',
        'id': e.pk,
        'created_at': e.created_at,
        'listing': listing,
        'name': e.name,
        'email': e.email,
        'phone': e.phone,
        'when': when,
        'party': party,
        'message': e.message,
        'status': e.status,
        'reply_subject': f'Your enquiry about {e.property.name if e.property_id else "your stay"}',
    }


@staff_member_required
@require_capability('orders.read')
def enquiries_list(request):
    from django.contrib import messages
    from django.shortcuts import redirect

    from plugins.installed.booking_marketplace.models import Enquiry, StayEnquiry

    if request.method == 'POST':
        if (denied := enforce(request, 'orders.write')) is not None:
            return denied
        model = StayEnquiry if request.POST.get('kind') == 'stay' else Enquiry
        new_status = request.POST.get('status', '')
        if new_status in ENQUIRY_STATUSES and model.objects.filter(
            pk=request.POST.get('id')
        ).update(status=new_status):
            messages.success(request, f'Enquiry marked {new_status}.')
        else:
            messages.error(request, 'That enquiry could not be updated.')
        return redirect(request.get_full_path())

    status = request.GET.get('status', 'new')
    if status not in (*ENQUIRY_STATUSES, 'all'):
        status = 'new'
    experiences = Enquiry.objects.select_related('service').order_by('-created_at')
    stays = StayEnquiry.objects.select_related('property', 'room_type').order_by('-created_at')
    if status != 'all':
        experiences = experiences.filter(status=status)
        stays = stays.filter(status=status)
    experiences = ds.only(request, experiences)
    if getattr(request, 'search_only', False):
        stays = stays.none()
    else:
        stays = ds.only(request, stays)
        if getattr(request, 'search_only', False):
            experiences = experiences.none()
    rows = sorted(
        [_enquiry_row(e) for e in experiences[:200]] + [_stay_enquiry_row(e) for e in stays[:200]],
        key=lambda row: row['created_at'],
        reverse=True,
    )
    counts = {
        s: Enquiry.objects.filter(status=s).count() + StayEnquiry.objects.filter(status=s).count()
        for s in ENQUIRY_STATUSES
    }
    return render(
        request,
        'booking_marketplace/dashboard/enquiries.html',
        {
            'rows': rows,
            'status': status,
            'tabs': [(s, counts[s]) for s in ENQUIRY_STATUSES],
            'statuses': ENQUIRY_STATUSES,
        },
    )


@staff_member_required
@require_capability('orders.read')
def stays_list(request):
    """Hotel and apartment bookings — which had no screen anywhere."""
    from django.utils import timezone

    from plugins.installed.booking_marketplace.models import StayBooking

    stays = ds.only(
        request, StayBooking.objects.select_related('property', 'room_type').order_by('-check_in')
    )[:200]
    upcoming = StayBooking.objects.filter(
        status='confirmed', check_out__gte=timezone.localdate()
    ).count()
    return render(
        request,
        'booking_marketplace/dashboard/stays.html',
        {'stays': stays, 'upcoming': upcoming},
    )


@staff_member_required
@require_capability('analytics.read')
def conversions_view(request):
    """Enquiries, bookings and their value, how far ahead guests ask, and where."""
    from plugins.installed.booking_marketplace.conversion_report import PERIODS, report

    try:
        days = int(request.GET.get('days') or 30)
    except ValueError:
        days = 30
    return render(
        request,
        'booking_marketplace/dashboard/conversions.html',
        {'report': report(days=days), 'periods': PERIODS},
    )
