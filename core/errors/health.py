"""Nightly health check: can this store still sell, and does it tell anyone?

Each app contributes the checks only it can make through the ``HEALTH_CHECKS``
filter (payments: a payment method is offered; orders: a cart can be priced;
storefront: the public pages load). Core adds its own: outgoing email is set up,
the order-email templates load, and uploads can be saved. Every one of those
broke on a live store in 2026 without anyone being told; a failure is now
recorded as an ErrorEvent and emailed the same night.
"""

from __future__ import annotations

import logging

logger = logging.getLogger('morpheus.errors.health')

# Contains "monitor", which core.utils.crawlers treats as a bot, so these
# requests are not counted as shoppers.
USER_AGENT = 'MorpheusHealthCheck/1.0 (monitor)'


def fetch_failures(paths: list[str]) -> list[str]:
    """GET each path on the public site (through the CDN, like a shopper); list failures."""
    import requests

    from core.utils.site import site_base_url

    base = site_base_url().rstrip('/')
    failures = []
    for path in paths:
        try:
            response = requests.get(
                base + path, timeout=20, headers={'User-Agent': USER_AGENT}, allow_redirects=True
            )
            if response.status_code >= 400:
                failures.append(f'{path} → {response.status_code}')
        except requests.RequestException as e:
            failures.append(f'{path} → {type(e).__name__}')
    return failures


# Every order email core sends (core.emails.handlers).
_EMAIL_TEMPLATES = (
    'order_placed', 'order_paid', 'order_fulfilled', 'shipment_sent', 'order_cancelled',
    'refund_issued', 'digital_download', 'welcome',
)  # fmt: skip


def _uploads_check() -> dict:
    """Save and delete a tiny file in the media storage, as an upload would.

    beta.irvingsurvival.com's media volume was created root-owned while the app
    runs as `morpheus`, so every upload failed with PermissionError, and the
    upload view only showed the merchant a message (2026-10-09).
    """
    import uuid

    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    try:
        saved = default_storage.save(f'health-check-{uuid.uuid4().hex}.txt', ContentFile(b'ok'))
        default_storage.delete(saved)
    except Exception as e:  # noqa: BLE001 — any failure here is the finding
        detail = (
            f"Images and files can't be uploaded: the store can't write to its media "
            f'storage ({type(e).__name__}: {e}). In Docker, the media volume must '
            f'belong to the user the app runs as.'
        )
        return {'name': 'Uploads can be saved', 'ok': False, 'detail': detail[:500]}
    return {'name': 'Uploads can be saved', 'ok': True, 'detail': ''}


_DOH_URL = 'https://cloudflare-dns.com/dns-query'
_EMAIL_AUTH_NAME = 'Sender domain is authenticated (SPF, DMARC)'


def smtp_configured() -> bool:
    """Module-level seam (tests patch it); the import stays lazy."""
    from core.email import smtp_configured as _configured  # noqa: PLC0415

    return _configured()


def _txt_records(name: str) -> list[str]:
    """TXT records for ``name`` over DNS-over-HTTPS (no resolver dependency,
    and the container has no ``dig``). Raises on any failure; callers treat
    that as "could not verify", never as "missing"."""
    import re  # noqa: PLC0415

    import requests  # noqa: PLC0415

    resp = requests.get(
        _DOH_URL,
        params={'name': name, 'type': 'TXT'},
        headers={'accept': 'application/dns-json'},
        timeout=5,
    )
    if resp.status_code != 200:
        raise RuntimeError(f'DNS-over-HTTPS answered {resp.status_code}')
    records = []
    for answer in resp.json().get('Answer') or []:
        if answer.get('type') != 16:
            continue
        raw = str(answer.get('data') or '')
        parts = re.findall(r'"((?:[^"\\]|\\.)*)"', raw)
        records.append(''.join(parts) if parts else raw.strip('"'))
    return records


def _sender_domain() -> str:
    """The domain mail goes out from: the merchant's sender, else the deployment's."""
    from email.utils import parseaddr  # noqa: PLC0415

    from django.conf import settings  # noqa: PLC0415

    address = ''
    try:
        from core.models import StoreSettings  # noqa: PLC0415

        row = StoreSettings.objects.first()
        address = (getattr(row, 'default_from_email', '') or '') if row else ''
    except Exception:  # noqa: BLE001 — a settings table outage is not a mail problem
        address = ''
    email = parseaddr(address or str(getattr(settings, 'DEFAULT_FROM_EMAIL', '') or ''))[1]
    return email.rsplit('@', 1)[-1].lower() if '@' in email else ''


def _email_auth_check() -> dict:
    """SPF + DMARC published for the sending domain, or the mail is filtered."""
    if not smtp_configured():
        return {
            'name': _EMAIL_AUTH_NAME,
            'ok': True,
            'detail': 'Not checked: no SMTP server is configured, so nothing is sent.',
        }
    domain = _sender_domain()
    if not domain:
        return {'name': _EMAIL_AUTH_NAME, 'ok': True, 'detail': 'Not checked: no sender address.'}
    try:
        spf = any(r.lower().startswith('v=spf1') for r in _txt_records(domain))
        dmarc = any(r.lower().startswith('v=dmarc1') for r in _txt_records(f'_dmarc.{domain}'))
    except Exception as e:  # noqa: BLE001 — unverifiable is not broken
        return {
            'name': _EMAIL_AUTH_NAME,
            'ok': True,
            'detail': f'{domain}: could not verify (DNS lookup failed: {e}).'[:500],
        }
    missing = [label for label, present in (('SPF', spf), ('DMARC', dmarc)) if not present]
    if missing:
        return {
            'name': _EMAIL_AUTH_NAME,
            'ok': False,
            'detail': (
                f'{domain} publishes no {" or ".join(missing)} record, so mail from it is '
                f'likely to be filtered. Add a TXT record "v=spf1 …" at {domain} and '
                f'"v=DMARC1; p=…" at _dmarc.{domain} with your DNS provider.'
            ),
        }
    return {'name': _EMAIL_AUTH_NAME, 'ok': True, 'detail': f'{domain}: SPF and DMARC published.'}


def _core_checks() -> list[dict]:
    from django.template.loader import get_template

    from core.email import smtp_configured

    missing = []
    for base in _EMAIL_TEMPLATES:
        try:
            get_template(f'emails/{base}.txt')
        except Exception:  # noqa: BLE001
            missing.append(base)
    email_ok = smtp_configured()
    return [
        _uploads_check(),
        _email_auth_check(),
        {
            'name': 'Outgoing email is set up',
            'ok': email_ok,
            'detail': ''
            if email_ok
            else 'Emails are written to the log instead of being sent: no SMTP server '
            'is configured (Settings → Notifications).',
        },
        {
            'name': 'Order email templates load',
            'ok': not missing,
            'detail': f'Missing: {", ".join(missing)}' if missing else '',
        },
    ]


def run_checks() -> list[dict]:
    """Core checks plus every app's ``HEALTH_CHECKS`` contribution."""
    from core.hooks import MorpheusEvents, hook_registry

    results = _core_checks()
    try:
        results = hook_registry.filter(MorpheusEvents.HEALTH_CHECKS, results) or results
    except Exception:  # noqa: BLE001 — one broken contributor must not hide the rest
        logger.warning('health: HEALTH_CHECKS filter failed', exc_info=True)
    return [r for r in results if isinstance(r, dict) and r.get('name')]


def run_and_report() -> list[dict]:
    """Run every check; record and email the failures. Returns the failures."""
    from core.errors.alerts import _errors_link, send_alert
    from core.errors.services import record_message
    from core.staff_alerts import tell_staff
    from core.utils.site import store_name

    failed = [r for r in run_checks() if not r.get('ok')]
    for r in failed:
        record_message(
            f'Health check failed: {r["name"]}. {r.get("detail", "")}'.strip(),
            level='error',
            source='health_check',
            exception_class='HealthCheckFailed',
        )
    if failed:
        name = store_name() or 'Your store'
        body = (
            'The nightly health check found a problem that can stop this store from '
            'selling or from telling customers about their orders:\n\n'
            + '\n'.join(f'- {r["name"]}: {r.get("detail") or "failed"}' for r in failed)
            + f'\n\nError log: {_errors_link()}\n'
        )
        send_alert(f'[{name}] Health check failed ({len(failed)})', body)
        tell_staff(
            'system.health',
            failed[0]['name'] + ': not working'
            if len(failed) == 1
            else f'The nightly check found {len(failed)} problems',
            '\n'.join(f'{r["name"]}: {r.get("detail") or "failed"}' for r in failed),
            url='/dashboard/errors/',
            subject='nightly',
        )
    return failed
