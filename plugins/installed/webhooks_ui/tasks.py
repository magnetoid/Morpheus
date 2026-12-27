"""Webhook delivery: one attempt per task, retries from a schedule, then dead-letter."""

from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from core.staff_alerts import tell_staff
from morph.celery import app

logger = logging.getLogger('morpheus.webhooks_ui')


#: Minutes to wait before each retry; after the last one the delivery is dead.
RETRY_MINUTES = (1, 5, 30, 120, 360, 720, 1440)


def _retry_waits() -> list[timedelta]:
    from plugins.registry import app_registry

    app_ = app_registry.get('webhooks_ui')
    raw = app_.get_config_value('retry_minutes', None) if app_ else None
    if not isinstance(raw, list):
        raw = RETRY_MINUTES
    return [timedelta(minutes=int(m)) for m in raw if str(m).isdigit() and int(m) > 0]


def _mark_refused(d, error) -> None:
    """A private or non-http(s) endpoint: the delivery fails without a retry
    (retrying would ask the same address again)."""
    logger.warning('webhook refused by egress gate: %s -> %s', d.id, error)
    d.status = 'failed'
    d.response_body = f'refused: {error}'
    d.save(update_fields=['status', 'response_body'])
    _tell_staff(d, 'its address was refused, so it was not tried again. Check the endpoint')


#: What a failed attempt writes.
_FAILED_FIELDS = [
    'status',
    'response_status',
    'response_body',
    'error_message',
    'next_retry_at',
]


def _tell_staff(d, why: str) -> None:
    tell_staff(
        'webhooks.failed',
        'A webhook could not be delivered',
        f'{d.event_name}: {why}. Send it again from the webhook log once that is fixed.',
        url='/dashboard/webhooks/deliveries/',
        subject=f'endpoint:{d.endpoint_id}',
    )


def _after_failure(d) -> None:
    """Schedule another attempt, or give up and tell the staff."""
    waits = _retry_waits()
    if d.attempts <= len(waits):
        # Never a Celery countdown: Redis hands out an unacknowledged task again
        # after its visibility timeout (an hour), and the receiver gets it twice.
        d.status = 'retrying'
        d.next_retry_at = timezone.now() + waits[d.attempts - 1]
        d.save(update_fields=_FAILED_FIELDS)
    else:
        d.status = 'dlq'
        d.next_retry_at = None
        d.save(update_fields=_FAILED_FIELDS)
        logger.warning(
            'webhooks_ui: %s delivery %s moved to DLQ after %d attempts',
            d.event_name,
            d.id,
            d.attempts,
        )
        _tell_staff(d, f'tried {d.attempts} times without an answer that counts, then given up')


@app.task(name='webhooks_ui.deliver', acks_late=True, time_limit=20, soft_time_limit=10)
def deliver_webhook(delivery_id: str) -> None:
    """Single delivery attempt. A failure sets when `send_due_retries` sends it again;
    moves to status='dlq' after the last wait of `retry_minutes`."""
    from core.hooks import MorpheusEvents
    from core.tasks import webhook_signature_headers
    from plugins.installed.webhooks_ui.models import WebhookDelivery
    from plugins.installed.webhooks_ui.services import build_signed_request_body

    try:
        d = WebhookDelivery.objects.select_related('endpoint').get(id=delivery_id)
    except WebhookDelivery.DoesNotExist:
        return
    # Idempotency guard: acks_late means a worker crash/timeout after the POST
    # gets the task REDELIVERED by the broker — without this check the same
    # delivery re-POSTs (duplicate downstream side effects). Replay explicitly
    # resets status to 'queued' first, so it still works.
    if d.status == 'delivered':
        logger.info('webhooks_ui: delivery %s already delivered; skipping redelivery', d.id)
        return
    if not d.endpoint.is_active:
        d.status = 'failed'
        d.error_message = 'endpoint inactive'
        d.save(update_fields=['status', 'error_message'])
        return

    d.status = 'delivering'
    d.attempts = (d.attempts or 0) + 1
    d.save(update_fields=['status', 'attempts'])

    body = build_signed_request_body(event_name=d.event_name, payload=d.payload)
    headers = {
        'Content-Type': 'application/json',
        'X-Morpheus-Event': d.event_name,
        **webhook_signature_headers(d.endpoint.secret or '', body),
        'X-Morpheus-Delivery': str(d.id),
        'X-Morpheus-Attempt': str(d.attempts),
    }

    success = False
    try:
        from core.net import UnsafeUrlError, outbound_request

        try:
            # The endpoint URL is merchant-supplied (and reachable by any agent
            # holding system.write): public hosts only, never a redirect.
            resp = outbound_request(
                'POST',
                d.endpoint.url,
                require_https=False,
                field='endpoint.url',
                data=body,
                headers=headers,
                timeout=10,
            )
        except UnsafeUrlError as e:
            _mark_refused(d, e)
            return
        d.response_status = resp.status_code
        d.response_body = (resp.text or '')[:5000]
        success = 200 <= resp.status_code < 300
        if not success:
            d.error_message = f'HTTP {resp.status_code}'
    except Exception as e:  # noqa: BLE001
        d.error_message = f'{type(e).__name__}: {e}'[:1000]

    if success:
        d.status = 'delivered'
        d.delivered_at = timezone.now()
        d.next_retry_at = None
        if d.event_name == MorpheusEvents.CUSTOMER_ANONYMISE:
            # The receiver needed the address to erase its own copy; the log does not.
            d.payload = {'customer': {'id': (d.payload.get('customer') or {}).get('id')}}
        d.save(
            update_fields=[
                'payload',
                'status',
                'response_status',
                'response_body',
                'error_message',
                'delivered_at',
                'next_retry_at',
            ]
        )
        return

    _after_failure(d)


#: Rows one sweep sends; the next minute takes the rest.
_SWEEP = 200


@app.task(name='webhooks_ui.send_due_retries', time_limit=60, soft_time_limit=50)
def send_due_retries() -> dict:
    """Queue every delivery whose wait is over. Each row is claimed by its own
    update, so overlapping sweeps send it once."""
    from plugins.installed.webhooks_ui.models import WebhookDelivery

    # The claim asks for the due time too: a row another sweep already sent may have
    # failed again and be waiting for its next time.
    rows = WebhookDelivery.objects.filter(status='retrying', next_retry_at__lte=timezone.now())
    sent = 0
    for pk in list(rows.order_by('next_retry_at').values_list('pk', flat=True)[:_SWEEP]):
        if not rows.filter(pk=pk).update(status='queued'):
            continue
        try:
            deliver_webhook.delay(str(pk))
        except Exception as e:  # noqa: BLE001 — the queue is down: the next sweep tries
            logger.warning('webhooks_ui: retry enqueue failed: %s', e)
            WebhookDelivery.objects.filter(pk=pk, status='queued').update(status='retrying')
            break
        sent += 1
    return {'sent': sent}
