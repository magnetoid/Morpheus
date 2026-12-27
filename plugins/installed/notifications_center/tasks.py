"""notifications_center background tasks."""

from __future__ import annotations

from celery import shared_task


@shared_task(name='notifications_center.send_daily_summary', ignore_result=True)
def send_daily_summary() -> int:
    """Every 15 minutes: send the daily summary once its hour has come."""
    from plugins.installed.notifications_center.summary import send_if_due

    return send_if_due()
