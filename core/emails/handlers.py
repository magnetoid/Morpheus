"""Hook → email mapping for the core transactional flow.

Each handler is wrapped with a try/except so a missing template, a typo
in a model field, or a flaky SMTP host can't bring down order placement.
SMTP failures still get logged so they're discoverable in observability.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from django.conf import settings
from django.db import transaction
from django.template.loader import render_to_string

from core.hooks import hook_registry
from core.log_formatters import redact_email
from morpheus import events

logger = logging.getLogger('morpheus.emails')

_REGISTERED = False


def register_handlers() -> None:
    """Idempotent: subscribe each domain event to its email sender."""
    global _REGISTERED  # noqa: PLW0603 — module-level once-guard
    if _REGISTERED:
        return
    hook_registry.register(events.ORDER_PLACED, on_order_placed, priority=70)
    hook_registry.register(events.ORDER_PAID, on_order_paid, priority=70)
    hook_registry.register(events.ORDER_FULFILLED, on_order_fulfilled, priority=70)
    hook_registry.register(events.FULFILLMENT_CREATED, on_fulfillment_created, priority=70)
    hook_registry.register(
        events.FULFILLMENT_TRACKING_ADDED, on_fulfillment_tracking_added, priority=70
    )
    hook_registry.register(events.ORDER_CANCELLED, on_order_cancelled, priority=70)
    hook_registry.register(events.ORDER_EDITED, on_order_edited, priority=70)
    hook_registry.register(events.PAYMENT_REFUNDED, on_payment_refunded, priority=70)
    hook_registry.register(events.CUSTOMER_REGISTERED, on_customer_registered, priority=70)
    # NOTE: cart-recovery email is owned solely by the cart_abandonment plugin's
    # consent-checked drip — core no longer sends on CART_ABANDONED.
    hook_registry.register('digital.tokens_issued', on_digital_tokens_issued, priority=70)
    _REGISTERED = True


# ── Senders ──────────────────────────────────────────────────────────────────


def on_order_placed(order: Any, **kwargs: Any) -> None:
    # Guests have no account — their only durable link to the order is this
    # tokenised URL (constant-time-compared in the confirmation view).
    from core.utils.site import site_base_url  # noqa: PLC0415 — avoid import cycle at app load

    track_url = ''
    token = getattr(order, 'public_token', '')
    if token:
        track_url = (
            f'{site_base_url().rstrip("/")}/order/confirmation/{order.order_number}/?token={token}'
        )
    _send(
        template_base='emails/order_placed',
        subject=f'Order #{order.order_number} received',
        to=_order_recipient(order),
        ctx={
            'order': order,
            'track_url': track_url,
            'order_links': _order_links(order, 'order_placed'),
        },
    )


def on_order_paid(order: Any, **kwargs: Any) -> None:
    _send(
        template_base='emails/order_paid',
        subject=f'Payment confirmed for order #{order.order_number}',
        to=_order_recipient(order),
        ctx={'order': order},
    )


def on_order_fulfilled(order: Any, **kwargs: Any) -> None:
    """The order's "on its way" email. With its one parcel recorded it lists
    that parcel's lines, else the order's. An order sent in several parcels
    gets one email per parcel instead (``on_fulfillment_created``), the last
    one included."""
    parcels = list(order.fulfillments.all()[:2])
    if len(parcels) > 1:
        return
    box = list(parcels[0].items.select_related('order_item')) if parcels else None
    _send(
        template_base='emails/order_fulfilled',
        subject=f'Order #{order.order_number} is on its way',
        to=_order_recipient(order),
        ctx={'order': order, 'box': box},
    )


def on_fulfillment_created(
    order: Any = None,
    fulfillment: Any = None,
    complete: bool = False,
    announced: bool = False,
    **kwargs: Any,
) -> None:
    """One parcel of an order. A parcel whose order's "on its way" email
    (``order_fulfilled``) went out with it is not announced again, so a buyer
    never gets two emails for one box."""
    if order is None or fulfillment is None or announced:
        return
    if _parcel_emails() == 'when_complete':
        # orders' parcel_emails: one email once the last parcel is sent, listing
        # every parcel and its tracking; nothing for the parcels before it.
        if not complete:
            return
        parcels = list(order.fulfillments.order_by('created_at'))
        if len(parcels) > 1:
            _send(
                template_base='emails/order_fulfilled',
                subject=f'Order #{order.order_number} is on its way',
                to=_order_recipient(order),
                ctx={
                    'order': order,
                    'parcels': [
                        {'fulfillment': p, 'items': list(p.items.select_related('order_item'))}
                        for p in parcels
                    ],
                },
            )
            return
    subject = (
        f'Order #{order.order_number} is on its way'
        if complete
        else f'Part of order #{order.order_number} is on its way'
    )
    _send(
        template_base='emails/shipment_sent',
        subject=subject,
        to=_order_recipient(order),
        ctx={
            'order': order,
            'fulfillment': fulfillment,
            'parcel_items': list(fulfillment.items.select_related('order_item')),
            'complete': complete,
        },
    )


def on_fulfillment_tracking_added(
    order: Any = None, fulfillment: Any = None, **kwargs: Any
) -> None:
    """A parcel's tracking arrived after its parcel went out (a label bought
    later), so the buyer gets it in its own short email."""
    if order is None or fulfillment is None or not fulfillment.tracking_number:
        return
    _send(
        template_base='emails/shipment_sent',
        subject=f'Tracking for order #{order.order_number}',
        to=_order_recipient(order),
        ctx={
            'order': order,
            'fulfillment': fulfillment,
            'parcel_items': list(fulfillment.items.select_related('order_item')),
            'tracking_added': True,
        },
    )


def on_order_cancelled(order: Any, **kwargs: Any) -> None:
    _send(
        template_base='emails/order_cancelled',
        subject=f'Order #{order.order_number} cancelled',
        to=_order_recipient(order),
        ctx={'order': order},
    )


def on_order_edited(
    order: Any = None,
    changes: Any = None,
    previous_total: Any = None,
    notify: bool = False,
    note: str = '',
    **kwargs: Any,
) -> None:
    """ "Your order was updated": the lines and total as they are now, after the
    merchant or Linda changed them (orders/editing.py). Sent only when the person
    editing asked for it. The link to pay, when one is due, comes from payments
    through ORDER_EMAIL_LINKS, so this module knows no payment route."""
    if order is None or not notify:
        return
    from core.utils.site import site_base_url  # noqa: PLC0415 — avoid import cycle at app load

    track_url = ''
    token = getattr(order, 'public_token', '')
    if token:
        track_url = (
            f'{site_base_url().rstrip("/")}/order/confirmation/{order.order_number}/?token={token}'
        )
    _send(
        template_base='emails/order_edited',
        subject=f'Order #{order.order_number} updated',
        to=_order_recipient(order),
        ctx={
            'order': order,
            'changes': list(changes or []),
            'previous_total': previous_total,
            'note': note,
            'track_url': track_url,
            'order_links': _order_links(order, 'order_edited'),
        },
    )


def on_digital_tokens_issued(order: Any = None, tokens: Any = None, **kwargs: Any) -> None:
    """Send the customer their download links after payment."""
    if order is None or not tokens:
        return
    to = getattr(order, 'email', None) or getattr(getattr(order, 'customer', None), 'email', None)
    if not to:
        return
    from core.utils.site import site_base_url  # noqa: PLC0415 — avoid import cycle at app load

    base = site_base_url() or ''

    def _row(t):
        variant = getattr(t.order_item, 'variant', None) if t.order_item_id else None
        # Pick the file we'll actually serve, so the format hint reflects
        # the real download (variant-level file wins when present).
        digital = (getattr(variant, 'digital_file', None) if variant else None) or getattr(
            t.product, 'digital_file', None
        )
        ext = ''
        if digital and getattr(digital, 'name', ''):
            ext = os.path.splitext(digital.name)[1].lstrip('.').upper()
        return {
            'product_name': t.product.name,
            'variant_name': getattr(variant, 'name', '') if variant else '',
            'format_hint': ext,  # 'PDF' / 'EPUB' / 'MP3' / ''
            'url': f'{base.rstrip("/")}/digital/download/{t.token}/',
            'expires_at': t.expires_at,
            'max_downloads': t.max_downloads,
        }

    download_links = [_row(t) for t in tokens]
    _send(
        template_base='emails/digital_download',
        subject=f'Your downloads — order #{order.order_number}',
        to=to,
        ctx={'order': order, 'links': download_links},
    )


def on_customer_registered(customer: Any = None, **kwargs: Any) -> None:
    if customer is None:
        return
    to = getattr(customer, 'email', None)
    if not to:
        return
    _send(
        template_base='emails/welcome',
        subject='Welcome',
        to=to,
        ctx={'customer': customer},
    )


def on_payment_refunded(
    refund: Any = None, order: Any = None, settled_as: str = '', **kwargs: Any
) -> None:
    """The refund email. ``settled_as`` says where the money went: '' back to
    the payment method, 'store_credit' or 'external' (paid back directly)."""
    target = order or getattr(refund, 'order', None)
    if target is None:
        return
    _send(
        template_base='emails/refund_issued',
        subject=f'Refund issued for order #{target.order_number}',
        to=_order_recipient(target),
        ctx={'order': target, 'refund': refund, 'settled_as': settled_as or ''},
    )


# ── Internals ────────────────────────────────────────────────────────────────


def _parcel_emails() -> str:
    """orders' ``parcel_emails`` setting: 'each_parcel' (the default) or
    'when_complete'."""
    from plugins.registry import app_registry  # noqa: PLC0415

    plugin = app_registry.get('orders')
    try:
        mode = plugin.get_config_value('parcel_emails', 'each_parcel') if plugin else ''
    except Exception:  # noqa: BLE001 — a config problem keeps the default
        mode = ''
    return mode if mode in ('each_parcel', 'when_complete') else 'each_parcel'


def _order_links(order: Any, key: str) -> list[dict]:
    """Links apps add under an order email (ORDER_EMAIL_LINKS), each a
    ``{'label', 'url'}`` with an http(s) URL; anything else is left out."""
    try:
        links = hook_registry.filter(events.ORDER_EMAIL_LINKS, [], order=order, key=key)
    except Exception:  # noqa: BLE001 — a link never stops the email
        return []
    out = []
    for link in links if isinstance(links, list) else []:
        if not isinstance(link, dict):
            continue
        label, url = str(link.get('label') or ''), str(link.get('url') or '')
        if label and url.startswith(('https://', 'http://')):
            out.append({'label': label, 'url': url})
    return out


def _order_recipient(order: Any) -> str | None:
    return getattr(order, 'email', None) or getattr(getattr(order, 'customer', None), 'email', None)


def send_templated_email(
    key: str,
    *,
    to: str | None,
    subject: str,
    ctx: dict | None = None,
    headers: dict | None = None,
    tag: str = '',
) -> None:
    """Send a transactional email by its registry ``key``.

    The public entry point for plugin-contributed emails (see
    ``Plugin.contribute_email_templates`` / ``EmailTemplateDef``). Renders
    ``emails/<key>.{txt,html}`` from the owning plugin's templates, but a
    merchant's dashboard override (cms.EmailTemplate, via the
    ``EMAIL_TEMPLATE_OVERRIDE`` filter) wins — exactly like the core
    transactional emails. ``subject`` is the fallback used when no override
    supplies one. ``headers`` (optional) rides through to the SMTP message —
    marketing sends pass the RFC 8058 one-click-unsubscribe pair. Failures
    are logged, never raised, so a sender that must know the email went out
    passes ``tag`` and listens for EMAIL_DELIVERED, which fires only then.
    """
    _send(
        template_base=f'emails/{key}',
        subject=subject,
        to=to,
        ctx=ctx or {},
        headers=headers,
        tag=tag,
    )


def _send(
    *,
    template_base: str,
    subject: str,
    to: str | None,
    ctx: dict,
    headers: dict | None = None,
    tag: str = '',
) -> None:
    if not to:
        return
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', '') or ''
    if not from_email:
        logger.debug('emails: DEFAULT_FROM_EMAIL not set, skipping %s', template_base)
        return

    # Dashboard-editable override wins. The merchant edits subject/body in
    # /dashboard/settings/emails/, gets stored on cms.EmailTemplate, and
    # we render with the standard Django template engine so all the
    # `{{ order.total }}` placeholders keep working.
    db_subject, db_text, db_html = _db_override(template_base, ctx)
    # A merchant who edited this email but left the HTML body blank wants their
    # text to be the message — NOT the shipped default HTML template silently
    # overriding it. So only fall back to the filesystem HTML when there is no
    # DB override at all.
    has_db_override = db_subject is not None or db_text is not None or db_html is not None
    if db_subject is not None:
        subject = db_subject
    text_body = db_text
    html_body = db_html

    if text_body is None:
        try:
            text_body = render_to_string(f'{template_base}.txt', ctx)
        except Exception as e:  # noqa: BLE001 — missing template is a soft failure
            logger.warning('emails: text template %s missing: %s', template_base, e)
            return
    if html_body is None and not has_db_override:
        try:
            html_body = render_to_string(f'{template_base}.html', ctx)
        except Exception:  # noqa: BLE001 — HTML version is optional
            html_body = None

    # Render here (fast, no I/O), but defer the SMTP round-trip to Celery: a
    # slow/dead mail host must not hold the order-placement transaction (and the
    # HTTP request) open, and the send gets real retries instead of a silent
    # swallow. In prod we enqueue on commit so a rolled-back order never emails;
    # under tests (CELERY_TASK_ALWAYS_EAGER) .delay() runs inline, so we call it
    # directly to keep mail.outbox populated synchronously.
    from core.emails.tasks import (
        deliver_email,  # noqa: PLC0415 — avoid celery import at module load
    )

    def _enqueue():
        try:
            deliver_email.delay(
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                from_email=from_email,
                to=to,
                headers=headers,
                # Only when set, so a message an older worker takes still fits it.
                **({'tag': tag} if tag else {}),
            )
        except Exception as e:  # noqa: BLE001 — broker down must never break the caller
            logger.warning(
                'emails: could not enqueue %s to %s: %s', template_base, redact_email(to), e
            )

    if getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False):
        _enqueue()
    else:
        transaction.on_commit(_enqueue)


def _db_override(template_base: str, ctx: dict) -> tuple[str | None, str | None, str | None]:
    """Merchant-edited copy for this email, via EMAIL_TEMPLATE_OVERRIDE.

    Fires the filter so the owning plugin (cms's EmailTemplate rows) can
    supply ``(subject, body_text, body_html)``; ``(None, None, None)``
    means no override and the caller falls back to the filesystem
    template.
    """
    key = template_base.split('/', 1)[-1]
    try:
        return hook_registry.filter(
            events.EMAIL_TEMPLATE_OVERRIDE, value=(None, None, None), key=key, ctx=ctx
        )
    except Exception as e:  # noqa: BLE001 — an override must never kill the send
        logger.warning('emails: template-override filter for %s failed: %s', key, e)
        return (None, None, None)
