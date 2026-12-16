"""The shop's public reply to a review: one writer for the dashboard and Linda."""

from __future__ import annotations

from django.utils import timezone

MAX_LENGTH = 2000


def set_reply(review, body: str) -> bool:
    """Store the reply, or remove it when ``body`` is empty. True when one is shown now."""
    body = (body or '').strip()[:MAX_LENGTH]
    review.merchant_reply = body
    review.merchant_reply_at = timezone.now() if body else None
    # `updated_at` is in the product page's cache key, so the reply shows at once.
    review.save(update_fields=['merchant_reply', 'merchant_reply_at', 'updated_at'])
    return bool(body)
