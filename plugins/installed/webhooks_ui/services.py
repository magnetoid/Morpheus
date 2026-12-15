"""Webhook delivery service."""

from __future__ import annotations

import logging

logger = logging.getLogger('morpheus.webhooks_ui')


def enqueue_delivery(*, endpoint, event_name: str, payload: dict):
    """Create a WebhookDelivery row and queue the celery task."""
    from plugins.installed.webhooks_ui.models import WebhookDelivery

    d = WebhookDelivery.objects.create(
        endpoint=endpoint,
        event_name=event_name,
        payload=payload,
        status='queued',
    )
    try:
        from plugins.installed.webhooks_ui.tasks import deliver_webhook

        deliver_webhook.delay(str(d.id))
    except Exception as e:  # noqa: BLE001
        logger.warning('webhooks_ui: enqueue failed: %s', e)
    return d


def build_signed_request_body(*, event_name: str, payload: dict) -> bytes:
    """Core's body (core.tasks._canonical_payload): the event's payload, the
    event name in the X-Morpheus-Event header — one shape for every receiver."""
    from core.tasks import _canonical_payload

    return _canonical_payload(payload)


def known_events() -> set[str]:
    """Every event name the platform has (`core.hooks.MorpheusEvents`)."""
    from core.hooks import MorpheusEvents

    return {v for k, v in vars(MorpheusEvents).items() if k.isupper() and isinstance(v, str)}


def unknown_events(names, *, already=()) -> dict[str, str]:
    """The names nothing ever fires, each with the closest real one ('' if none).

    A misspelt name used to be saved and the endpoint simply never heard anything.
    Names the endpoint already had are left alone: an app may fire its own.
    """
    import difflib

    known = known_events()
    out = {}
    for name in names:
        if name == '*' or name in known or name in already:
            continue
        close = difflib.get_close_matches(name, sorted(known), n=1, cutoff=0.6)
        out[name] = close[0] if close else ''
    return out


#: What a merchant may send again: gave up, or never left.
REPLAYABLE = ('failed', 'dlq')


def replay(deliveries) -> int:
    """Send these failed deliveries again from their first attempt; returns how many.

    Each row is claimed with its own update, so two clicks send it once.
    """
    from plugins.installed.webhooks_ui.models import WebhookDelivery
    from plugins.installed.webhooks_ui.tasks import deliver_webhook

    sent = 0
    for pk, status in list(deliveries.filter(status__in=REPLAYABLE).values_list('pk', 'status')):
        claimed = WebhookDelivery.objects.filter(pk=pk, status__in=REPLAYABLE).update(
            status='queued',
            attempts=0,
            error_message='',
            response_status=None,
            response_body='',
            delivered_at=None,
            next_retry_at=None,
        )
        if not claimed:
            continue
        try:
            deliver_webhook.delay(str(pk))
        except Exception as e:  # noqa: BLE001 — the queue is down: leave it replayable
            logger.warning('webhooks_ui: replay enqueue failed: %s', e)
            WebhookDelivery.objects.filter(pk=pk, status='queued').update(status=status)
            break
        sent += 1
    return sent
