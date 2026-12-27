"""Dashboard moderation surface for catalog reviews.

The plugin already owns the storefront write endpoint (views.add_review).
This module owns the merchant-facing list + approve/hide/respond
actions so the whole reviews surface stays inside its own plugin.
"""

from __future__ import annotations

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.authz import require_capability
from plugins import dashboard_search as ds

AGENT_TOOLS = {
    'review_action': 'reviews.hide',  # reviews.approve publishes one
    'review_respond': 'reviews.reply',
}

_FILTER_CHOICES = (
    ('all', 'All'),
    ('approved', 'Approved'),
    ('waiting', 'Waiting'),
    ('hidden', 'Hidden'),
    ('low_star', '1-2 stars'),
)


#: How long a new review is asked about; one left alone longer stays unpublished.
WAITING_DAYS = 30


def waiting(qs):
    """Reviews nobody has decided on: a buyer's publishes itself, so an unpublished one
    of theirs is one the shop hid; anybody else's waits until the shop shows or hides it."""
    from datetime import timedelta

    from django.utils import timezone

    return qs.filter(
        is_approved=False,
        is_verified_purchase=False,
        moderated_at__isnull=True,
        created_at__gte=timezone.now() - timedelta(days=WAITING_DAYS),
    )


def decide(review, *, approved: bool) -> None:
    """Show or hide ``review``, and note that the shop has decided."""
    from django.utils import timezone

    review.is_approved = approved
    review.moderated_at = timezone.now()
    review.save(update_fields=['is_approved', 'moderated_at', 'updated_at'])


def on_today(value, **kwargs):
    """DASHBOARD_TODAY: the reviews the Waiting filter lists."""
    from core.today import item, plural
    from plugins.installed.catalog.models import Review

    n = waiting(Review.objects.all()).count()
    value.append(
        item(
            'reviews.waiting',
            plural(n, 'review to approve', 'reviews to approve'),
            n,
            '/dashboard/reviews/?filter=waiting',
            capability='cms.read',
            icon='star',
        )
    )
    return value


@staff_member_required
@require_capability('cms.read')
def reviews_list(request):
    """List + filter reviews. Default to 'all' so newcomers see everything."""
    from plugins.installed.catalog.models import Review

    selected = (request.GET.get('filter') or 'all').lower()
    qs = Review.objects.select_related('product', 'customer').order_by('-created_at')
    if selected == 'approved':
        qs = qs.filter(is_approved=True)
    elif selected == 'waiting':
        qs = waiting(qs)
    elif selected == 'hidden':
        qs = qs.filter(is_approved=False)
    elif selected == 'low_star':
        qs = qs.filter(rating__lte=2)
    rows = list(ds.only(request, qs)[:200])

    counts = {
        'all': Review.objects.count(),
        'approved': Review.objects.filter(is_approved=True).count(),
        'waiting': waiting(Review.objects.all()).count(),
        'hidden': Review.objects.filter(is_approved=False).count(),
        'low_star': Review.objects.filter(rating__lte=2).count(),
    }

    return render(
        request,
        'reviews/dashboard/list.html',
        {
            'rows': rows,
            'filters': _FILTER_CHOICES,
            'counts': counts,
            'selected_filter': selected,
            'active_nav': 'reviews',
        },
    )


@staff_member_required
@require_capability('cms.write')
@require_POST
def review_action(request, review_id):
    """Approve / hide / unhide a single review. POST-only."""
    from plugins.installed.catalog.models import Review

    review = get_object_or_404(Review, pk=review_id)
    action = (request.POST.get('action') or '').lower()
    if action == 'approve':
        decide(review, approved=True)
        messages.success(request, f'Approved review on {review.product.name}.')
    elif action == 'hide':
        decide(review, approved=False)
        messages.success(request, f'Hid review on {review.product.name}.')
    else:
        messages.error(request, 'Nothing was changed: reload the page and try again.')
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or '/dashboard/reviews/'
    return redirect(next_url)


@staff_member_required
@require_capability('cms.write')
@require_POST
def review_respond(request, review_id):
    """Save the shop's public reply, shown under the review on the product page; an
    empty one removes it."""
    from plugins.installed.catalog.models import Review
    from plugins.installed.reviews.replies import set_reply

    review = get_object_or_404(Review, pk=review_id)
    if set_reply(review, request.POST.get('body') or ''):
        messages.success(request, f'Posted your reply on {review.product.name}.')
    else:
        messages.success(request, f'Removed the reply on {review.product.name}.')
    return redirect('/dashboard/reviews/')
