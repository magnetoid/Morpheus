"""
Morpheus CMS — Celery Configuration.

Wires the Celery app to Django settings, hooks OpenTelemetry + Sentry, and
captures every task failure into the observability ErrorEvent table so the
merchant dashboard can see them.
"""

# ruff: noqa: PLC0415, S110
# Inline imports are intentional in this file — observability + plugins
# may not be importable at Celery bootstrap time; the defensive
# try/except/pass blocks keep boot resilient.

from __future__ import annotations

import logging
import os

from celery import Celery
from celery.signals import task_failure, task_prerun, task_retry

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'morph.settings')

logger = logging.getLogger('morpheus.celery')

app = Celery('morpheus')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()

# ── Beat schedule ────────────────────────────────────────────────────────────
# Long-running periodic jobs live here so the merchant doesn't need to set up
# cron entries in Coolify. Each entry runs on the `beat` container.
from celery.schedules import crontab  # noqa: E402

_CORE_BEAT_SCHEDULE = {
    # The error log told nobody; these two do. The health check runs before the
    # digest so a failure it records is in that morning's email too.
    'core-health-nightly': {
        'task': 'core.errors.tasks.nightly_health_check',
        'schedule': crontab(hour=5, minute=0),  # 05:00 UTC daily
    },
    'core-errors-digest': {
        'task': 'core.errors.tasks.error_digest_task',
        'schedule': crontab(hour=6, minute=30),  # 06:30 UTC daily
    },
    # Prune the error log nightly so the table stays bounded on noisy
    # storefronts. 30-day retention; older rows are deleted.
    'core-errors-prune': {
        'task': 'core.errors.tasks.prune_errors_task',
        'schedule': crontab(hour=3, minute=15),  # 03:15 UTC daily
    },
    # Sign-in log entries carry IP addresses (personal data): keep 90 days.
    'core-sign-ins-prune': {
        'task': 'core.auth.tasks.prune_sign_ins_task',
        'schedule': crontab(hour=3, minute=20),  # 03:20 UTC daily
    },
    # Check upstream for a new Morpheus version once a day; caches the result
    # so the dashboard can flag "update available" without a per-request fetch.
    'core-check-for-updates': {
        'task': 'core.tasks.check_for_updates',
        'schedule': crontab(hour=4, minute=45),  # 04:45 UTC daily
    },
    # Expired sessions are deleted daily: database sessions are never removed
    # otherwise, and every store had a row per crawler hit until v0.113.0.
    # The country database core/geo.py reads; DB-IP publishes a new one each month.
    'core-update-geoip': {
        'task': 'core.tasks.update_geoip_database',
        'schedule': crontab(day_of_month='3,17', hour=3, minute=40),
    },
    'core-clear-sessions': {
        'task': 'core.tasks.clear_expired_sessions',
        'schedule': crontab(hour=4, minute=15),  # 04:15 UTC daily
    },
    # Drain the transactional outbox into NATS JetStream every minute. Events are
    # written to OutboxEvent in the SAME DB transaction as the domain mutation
    # (core/hooks.py), and this is the ONLY path that publishes them. The task
    # existed but was scheduled nowhere, so events accumulated undelivered and the
    # at-least-once guarantee was broken; this restores it (and bounds the table).
    'core-outbox-publish': {
        'task': 'core.tasks.process_outbox',
        'schedule': crontab(minute='*'),  # every minute
    },
    # Linda's morning briefing — an agentic read-only review of the last 24h,
    # rendered on the dashboard home. No-ops unless Settings → General →
    # "Linda's daily briefing" is on AND an AI provider is configured.
    # An answer of Linda's that its asker left before seeing is emailed to them,
    # while Settings → AI → Janus says so (core/assistant/followup.py).
    'assistant-email-unseen-answers': {
        'task': 'core.assistant.tasks.email_unseen_answers',
        'schedule': crontab(minute='*'),
    },
    'assistant-daily-briefing': {
        'task': 'core.assistant.tasks.daily_briefing',
        'schedule': crontab(hour=6, minute=0),  # 06:00 UTC daily
    },
}

# Celery takes its configuration from Django settings (config_from_object
# above), and the first read of ``app.conf`` loads it from there — so the
# ``app.conf.beat_schedule = {...}`` assignment this block used to be was
# silently replaced, and not one of these jobs ever ran in production (found
# 2026-09-28: the error log had never been pruned, the update check never ran).
# They go into the settings dict the apps add their own jobs to, which is the
# dict the scheduler reads. Guarded by core/tests/test_beat_schedule.py.
from django.conf import settings as _settings  # noqa: E402

_settings.CELERY_BEAT_SCHEDULE.update(_CORE_BEAT_SCHEDULE)

# Self-improvement engine — registers ingest/analyze/digest tasks.
try:
    from core.self_improvement.tasks import register_beat_schedule as _si_register

    _si_register(app.conf.beat_schedule)
except Exception:  # noqa: BLE001 — beat boot must not fail on engine import error
    pass

# Observability bootstrap — fail-soft: missing OTel deps must not break workers.
try:
    from core.observability import init_observability

    init_observability()
except Exception as e:  # noqa: BLE001
    logger.debug('celery: observability init skipped: %s', e)

try:
    from core.sentry import init_sentry

    init_sentry()
except Exception as e:  # noqa: BLE001
    logger.debug('celery: sentry init skipped: %s', e)


@task_prerun.connect
def _follow_app_switches(**_kwargs):
    """Every task runs on the apps the store has switched on.

    A switch flipped on the dashboard bumps a token; this worker re-reads the
    stored switches before its next task (`AppRegistry.reconcile`, one cache read
    while nothing changed), so a task for an app switched off finds its hooks
    silent, and one for an app switched on finds them wired. Beat is not a task
    runner: a schedule an app adds starts or stops at the next restart.
    """
    try:
        from plugins.registry import app_registry

        app_registry.reconcile()
    except Exception as e:  # noqa: BLE001 — a task runs on the apps it has
        logger.warning('celery: could not follow the stored app switches: %s', e)


@task_failure.connect
def _on_task_failure(
    sender=None, task_id=None, exception=None, traceback=None, einfo=None, **kwargs
):
    """Persist task failures into the ErrorEvent table + Redis deadletter."""
    msg = str(exception)[:5000]
    stack = (str(einfo) if einfo else '')[:20000]
    try:
        # Error capture is a core system (ADR 0025) — record into core.errors so
        # task failures share the fingerprinted table + self-improvement feed.
        from core.errors.services import record_error, record_message

        meta = {'source': 'celery', 'task': sender.name if sender else '', 'task_id': task_id or ''}
        if exception is not None:
            record_error(exception, kind='server', extra=meta)
        else:
            record_message(msg, kind='server', source='celery', stack_trace=stack, extra=meta)
    except Exception as e:  # noqa: BLE001 — capture outage must not block worker
        logger.debug('celery: failed to record_error: %s', e)

    try:
        from django.core.cache import cache

        cache.set(
            f'morpheus:deadletter:{task_id}',
            {'task': sender.name if sender else '', 'message': msg, 'stack': stack[:2000]},
            timeout=60 * 60 * 24 * 7,
        )
    except Exception as e:  # noqa: BLE001 — cache outage must not block worker
        logger.debug('celery: failed to write deadletter: %s', e)


@task_retry.connect
def _on_task_retry(sender=None, request=None, reason=None, einfo=None, **kwargs):
    """A task retry is recorded while detailed capture is on (core/errors/mode.py).

    A retry is not a failure yet, but a task that keeps retrying is the first
    sign of one (a provider timing out, a lock held too long).
    """
    try:
        from core.errors.mode import detailed_active

        if not detailed_active():
            return
        from core.errors.services import record_message

        name = getattr(sender, 'name', '') or ''
        record_message(
            f'Task {name} is retrying: {reason}'[:2000],
            level='warning',
            source='celery',
            exception_class=type(reason).__name__ if isinstance(reason, BaseException) else 'Retry',
            stack_trace=(str(einfo) if einfo else '')[:20000],
            extra={
                'task': name,
                'task_id': getattr(request, 'id', '') or '',
                'retries': getattr(request, 'retries', 0),
            },
        )
    except Exception as e:  # noqa: BLE001 — capture outage must not block worker
        logger.debug('celery: failed to record a retry: %s', e)


@app.task(bind=True, ignore_result=True)
def debug_task(self):
    print(f'Request: {self.request!r}')
