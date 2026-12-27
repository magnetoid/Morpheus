"""Something went wrong and a person at the store has to act on it.

``tell_staff()`` fires STAFF_ALERT once the caller's transaction commits. The app
where it happened calls it; notifications_center shows it in the bell and lists it
in the daily summary email. With no such app on, nothing happens: the order's
timeline or the error log still holds the record.

Only for what a merchant can do something about. An error in the code belongs in
the error log, which has its own digest (``core/errors/alerts.py``).
"""

from __future__ import annotations

import logging

from django.db import transaction

logger = logging.getLogger('morpheus.staff_alerts')


def tell_staff(kind: str, title: str, body: str = '', *, url: str = '', subject: str = '') -> None:
    """``kind`` is one of notifications_center's ``KINDS`` (its label, level and who
    may see it live there). ``subject`` names what it is about, so a repeat adds to
    the unread notification instead of making another. Never raises: an alert must
    not break what it reports on."""
    from core.errors.services import redact_secrets
    from core.hooks import MorpheusEvents, hook_registry

    payload = {
        'kind': kind,
        'title': redact_secrets(str(title))[:200],
        'body': redact_secrets(str(body or ''))[:1000],
        'url': url,
        'subject': str(subject or ''),
    }

    def _fire() -> None:
        try:
            hook_registry.fire(MorpheusEvents.STAFF_ALERT, **payload)
        except Exception:  # noqa: BLE001 — see the docstring
            logger.warning('staff alert %s could not be sent', kind, exc_info=True)

    transaction.on_commit(_fire)
