"""The daily summary: yesterday's numbers, what waits today, what went wrong.

Nothing in it is worked out here and no model writes it. The numbers are the home
page's (DASHBOARD_KPIS, asked for yesterday), what waits is ``core.today.collect()``,
and what went wrong is the failures staff were told about in the bell.
"""

from __future__ import annotations

import logging
from datetime import datetime, time, timedelta
from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models.functions import Coalesce
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.authz import viewer
from core.utils.site import site_base_url, store_name, store_timezone
from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.notifications_center.models import Notification
from plugins.installed.notifications_center.services import CAPABILITIES, FAILURES

logger = logging.getLogger('morpheus.notifications_center.summary')

#: A summary this many hours past its time is skipped: switching it on in the
#: afternoon should not send a morning email.
LATE_HOURS = 3
MAX_PROBLEMS = 10
#: A number with nothing to compare it to, or the same as the day before.
_NO_CHANGE = (None, '', '—', '+0.0%', '+0%')
#: {'day': iso date, 'to': the addresses that have that day's summary}
_SENT = 'daily_summary_sent'


def _yesterday(now: datetime) -> SimpleNamespace:
    """Yesterday on the store's clock, in the shape DASHBOARD_KPIS handlers read."""
    tz = store_timezone()
    today = now.astimezone(tz).date()

    def midnight(days_ago: int) -> datetime:
        return datetime.combine(today - timedelta(days=days_ago), time.min, tzinfo=tz)

    day = (today - timedelta(days=1)).isoformat()
    return SimpleNamespace(
        start=midnight(1),
        end=midnight(0),
        prev_start=midnight(2),
        prev_end=midnight(1),
        preset='',
        label='yesterday',
        days=1,
        from_str=day,
        to_str=day,
    )


def _problems(since: datetime) -> list[dict]:
    """Each failure of the last day once, however many staff were told."""
    rows = (
        Notification.objects.filter(kind__in=FAILURES)
        .annotate(at=Coalesce('last_at', 'created_at'))
        .filter(at__gte=since)
        .order_by('-at')
    )
    out: dict[tuple, dict] = {}
    for n in rows[:500]:
        # Snoozing and waking move `last_at`; what counts is when it last happened.
        if n.history and (parse_datetime(n.history[0].get('at') or '') or n.created_at) < since:
            continue
        out.setdefault(
            (n.kind, n.group_key, n.title), {'kind': n.kind, 'title': n.title, 'url': n.action_url}
        )
    return list(out.values())


def build(now: datetime | None = None, user=None) -> dict:
    """What the email says, as plain data with full addresses. For ``user`` (the preview),
    only what their role may open; the email itself goes to addresses an owner chose."""
    from core.today import collect

    now = now or timezone.now()
    day = _yesterday(now)
    base = site_base_url().rstrip('/')

    def full(url: str) -> str:
        return f'{base}{url}' if (url or '').startswith('/') else (url or '')

    numbers = hook_registry.filter(MorpheusEvents.DASHBOARD_KPIS, value=[], date_range=day) or []
    can = viewer(user) if user is not None else (lambda capability: True)
    numbers = [n for n in numbers if can(n.get('capability') or 'system.read')]
    problems = [p for p in _problems(now - timedelta(days=1)) if can(CAPABILITIES[p['kind']])]
    return {
        'store': store_name(),
        'day': day.start.date(),
        'numbers': [
            {
                'label': n['label'],
                'value': n['value'],
                'delta': '' if n.get('delta') in _NO_CHANGE else n['delta'],
            }
            for n in numbers
        ],
        'waiting': [
            {'label': f'{row["count"]} {row["label"]}', 'url': full(row['url'])}
            for row in collect(user)
        ],
        'problems': [{**p, 'url': full(p['url'])} for p in problems[:MAX_PROBLEMS]],
        'more_problems': max(0, len(problems) - MAX_PROBLEMS),
        'dashboard_url': f'{base}/dashboard/',
        'notifications_url': f'{base}/dashboard/notifications/',
        'settings_url': f'{base}/dashboard/settings/notifications/',
    }


def owners() -> list[str]:
    """The store's owners. Never ERROR_ALERT_EMAILS or the public contact address
    (``core.errors.alerts``): those may be a developer or a shared inbox, and this
    email holds sales figures."""
    found = (
        get_user_model()
        .objects.filter(is_superuser=True, is_active=True)
        .exclude(email='')
        .values_list('email', flat=True)
    )
    return sorted(set(found))


def recipients(configured: str) -> list[str]:
    named = [e.strip() for e in (configured or '').replace(';', ',').split(',')]
    return list(dict.fromkeys(e for e in named if '@' in e)) or owners()


def _mark(plugin, day: str, address: str, *, sent: bool) -> bool:
    """Note under a row lock that ``address`` has ``day``'s summary (or, with
    ``sent=False``, that it does not after all). False when it was noted already."""
    from plugins.models import PluginConfig

    PluginConfig.objects.get_or_create(plugin_name=plugin.name)
    with transaction.atomic():
        row = PluginConfig.objects.select_for_update().get(plugin_name=plugin.name)
        noted = (row.config or {}).get(_SENT) or {}
        to = list(noted.get('to') or []) if noted.get('day') == day else []
        if sent and address in to:
            return False
        to = [*to, address] if sent else [a for a in to if a != address]
        row.config = {**(row.config or {}), _SENT: {'day': day, 'to': to}}
        row.save(update_fields=['config', 'updated_at'])
    plugin.invalidate_config_cache()
    return True


def send_if_due(now: datetime | None = None) -> int:
    """Send today's summary once its hour has come. Returns how many it went to."""
    from plugins.registry import app_registry

    plugin = app_registry.get('notifications_center')
    if plugin is None or not app_registry.is_active(plugin.name):
        return 0  # the schedule outlives a switch-off until the next restart
    if not plugin.get_config_value('daily_summary', False):
        return 0
    now = now or timezone.now()
    local = now.astimezone(store_timezone())
    try:
        hour = min(23, max(0, int(plugin.get_config_value('daily_summary_hour', 8))))
    except (TypeError, ValueError):
        hour = 8
    if not hour <= local.hour < hour + LATE_HOURS:
        return 0
    to = recipients(str(plugin.get_config_value('daily_summary_emails', '') or ''))
    if not to:
        logger.warning('daily summary: nobody to send it to')
        return 0
    day = local.date().isoformat()
    noted = plugin.get_config_value(_SENT) or {}
    if noted.get('day') == day and set(to) <= set(noted.get('to') or []):
        return 0
    summary = build(now)
    subject = f'{summary["store"]}: your summary for {summary["day"]:%A, %-d %B}'
    text = render_to_string('emails/daily_summary.txt', {'summary': summary})
    html = render_to_string('emails/daily_summary.html', {'summary': summary})
    return sum(_send(plugin, day, address, subject, text, html) for address in to)


def _send(plugin, day: str, address: str, subject: str, text: str, html: str) -> bool:
    """Queue one address's email. One the queue refuses is tried again in 15 minutes."""
    from core.emails.tasks import deliver_email

    if not _mark(plugin, day, address, sent=True):
        return False
    try:
        deliver_email.delay(
            subject=subject,
            text_body=text,
            html_body=html,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=address,
        )
    except Exception:  # noqa: BLE001 — the queue is down: the others still get theirs
        logger.warning('daily summary: could not be queued', exc_info=True)
        _mark(plugin, day, address, sent=False)
        return False
    return True
