"""Support chat by email: a reply the shopper has not seen is emailed to them, and
their answer by email comes back into the chat.

The email names the chat in its subject (``[#chat-<ref>]``). With a mailbox
connected to the CRM inbox it is sent from that mailbox, so the shopper's answer
lands there and the next sync (``inbox._import``) hands it to
:func:`take_email_reply`. Without one it goes out as the store's own email with
a link back to the chat, and cannot be answered by email.
"""

from __future__ import annotations

import logging
import re
import secrets
from datetime import timedelta

from django.utils import timezone

logger = logging.getLogger('morpheus.crm.chat_email')

#: An email still unsent this long after it was queued was lost on the way (a
#: refused enqueue is only logged), so the next sweep sends it again. Delivery
#: retries end well inside it.
QUEUED_FOR = timedelta(hours=1)
_TAG = 'crm-chat'

#: A reply older than this is never emailed: switching the setting on does not
#: mail a store's old chats.
MAX_LATE = timedelta(days=1)
#: The longest wait a merchant can set: shorter than MAX_LATE, or nothing would qualify.
MAX_DELAY_MINUTES = 1380
_REF = re.compile(r'\[#chat-([0-9a-f]{12})\]')
# Where a mail client starts quoting the message being answered, in the languages
# the stores serve, plus our own email's last lines.
_QUOTE_START = re.compile(
    r'^(?:'
    r'>|-{2,}\s*(?:original message|izvorna poruka|originalna poruka)'
    r'|_{5,}'
    r'|(?:from|od|von|de|da):\s.+'
    r'|.*\b(?:wrote|schrieb|napisao|napisala|napisa|написао|написала|a écrit|escribió|ha scritto)'
    r'\s*:?\s*$'
    r'|reply to this email to answer'
    r')',
    re.I | re.M,
)
_NOT_TEXT = re.compile(r'<(head|style|script)\b.*?</\1\s*>', re.I | re.S)


def _setting(key: str, default, *, fresh: bool = True):
    from plugins.registry import app_registry

    app = app_registry.get('crm')
    if app is None:
        return default
    if fresh:
        # A worker would otherwise keep the value it first read.
        app.invalidate_config_cache()
    value = app.get_config_value(key, default)
    return default if value is None else value


def require_email(*, fresh: bool = True) -> bool:
    return bool(_setting('chat_require_email', False, fresh=fresh))


def reply_delay_minutes() -> int:
    """Minutes an unseen reply waits before it is emailed; 0 = never."""
    try:
        return max(0, min(MAX_DELAY_MINUTES, int(_setting('chat_email_replies_after_minutes', 0))))
    except (TypeError, ValueError):
        return 0


def subject_tag(thread) -> str:
    if not thread.reply_ref:
        thread.reply_ref = secrets.token_hex(6)
        thread.save(update_fields=['reply_ref'])
    return f'[#chat-{thread.reply_ref}]'


def chat_url(thread) -> str:
    """The shop with its chat open. It names no chat: anyone who held the link could
    otherwise read what is written in it, so a shopper on another device starts anew
    (a signed-in one gets their open chat back)."""
    from morpheus.core import site_base_url

    return f'{site_base_url()}/?support_chat=1'


def _mailbox():
    from plugins.installed.crm.models import MailAccount

    return MailAccount.objects.filter(is_active=True).order_by('created_at').first()


def _send(thread, replies, to: str, tag: str = '') -> bool:
    """True when the email went out now (from a mailbox); False when it was queued."""
    from core.utils.site import store_name

    store = store_name()
    subject = f'{store}: a reply to your message {subject_tag(thread)}'
    url = chat_url(thread)
    mailbox = _mailbox()
    if mailbox is None:
        from core.emails import send_templated_email

        send_templated_email(
            'crm_chat_reply',
            to=to,
            subject=subject,
            ctx={'replies': replies, 'url': url, 'store': store},
            tag=tag,
        )
        return False
    from plugins.installed.crm.inbox import send_message

    text = '\n\n'.join(r.body for r in replies)
    body = (
        f'{text}\n\n'
        'Reply to this email to answer, or continue the chat on our site:\n'
        f'{url}\n\n— {store}'
    )
    send_message(mailbox, to=[to], subject=subject, body_text=body, customer=thread.customer)
    return True


def email_unseen_replies(now=None) -> int:
    """Email each shopper the staff replies they have not seen; how many emails went."""
    from core.email import smtp_configured
    from plugins.installed.crm.models import ChatThread
    from plugins.registry import app_registry

    # The beat schedule outlives a switch-off until the next restart.
    if not app_registry.is_active('crm'):
        return 0
    delay = reply_delay_minutes()
    # The store's own email only logs a message while no server is set: claiming a
    # reply then would lose it. A mailbox sends through its own server.
    if not delay or not (smtp_configured() or _mailbox() is not None):
        return 0
    now = now or timezone.now()
    due = now - timedelta(minutes=delay)
    oldest = now - MAX_LATE
    threads = ChatThread.objects.filter(
        messages__sender='staff',
        messages__created_at__lte=due,
        messages__created_at__gte=oldest,
    ).distinct()
    sent = 0
    for thread in threads.select_related('customer'):
        to = thread.recipient()
        queued = thread.email_queued_at
        if not to or (queued and queued > now - QUEUED_FOR):
            continue
        since = max(t for t in (thread.customer_seen_at, thread.emailed_through, oldest) if t)
        replies = list(
            thread.messages.filter(sender='staff', created_at__gt=since, created_at__lte=due)
        )
        if not replies:
            continue
        # Claimed first, so two overlapping runs email a reply once. The mark moves
        # only once the email is sent (on_email_delivered).
        claim = ChatThread.objects.filter(pk=thread.pk)
        claim = (
            claim.filter(email_queued_at=queued)
            if queued
            else claim.filter(email_queued_at__isnull=True)
        )
        if not claim.update(email_queued_at=now, email_queued_through=replies[-1].created_at):
            continue
        try:
            if _send(thread, replies, to, tag=f'{_TAG}:{thread.pk}:{now.isoformat()}'):
                _delivered(thread.pk, now)
        except Exception as e:  # noqa: BLE001 — drop the claim; the next run tries again
            logger.warning('crm.chat_email: thread %s not emailed: %s', thread.pk, e)
            ChatThread.objects.filter(pk=thread.pk, email_queued_at=now).update(
                email_queued_at=None, email_queued_through=None
            )
            continue
        sent += 1
    return sent


def _delivered(pk, queued_at) -> None:
    from django.db.models import F

    from plugins.installed.crm.models import ChatThread

    ChatThread.objects.filter(pk=pk, email_queued_at=queued_at).update(
        emailed_through=F('email_queued_through'), email_queued_at=None, email_queued_through=None
    )


def on_email_delivered(tag='', **kwargs) -> None:
    """EMAIL_DELIVERED: a reply email went out, so its replies count as emailed."""
    from datetime import datetime

    if not tag.startswith(f'{_TAG}:'):
        return
    try:
        _, pk, queued_at = tag.split(':', 2)
        _delivered(pk, datetime.fromisoformat(queued_at))
    except ValueError:
        logger.warning('crm.chat_email: unreadable delivery tag %s', tag)


def _answer_text(row) -> str:
    from django.utils.html import strip_tags

    from plugins.installed.crm.mail_render import _split_html, _split_text

    text = (row.body_text or '').replace('\r\n', '\n').replace('\r', '\n').strip()
    if not text and row.body_html:
        html = _NOT_TEXT.sub('', _split_html(row.body_html)[0])
        html = re.sub(r'<br\s*/?>|</(?:p|div)>', '\n', html, flags=re.I)
        text = strip_tags(html).replace('\xa0', ' ')
    text = _split_text(text)[0]
    found = _QUOTE_START.search(text)
    if found and text[: found.start()].strip():
        text = text[: found.start()]
    return '\n'.join(line.rstrip() for line in text.strip().splitlines()).strip()


def take_email_reply(row) -> bool:
    """Put a shopper's answer by email into their chat; False when it is not one.

    It counts only when it names a chat and comes from that chat's own address:
    anyone can write a subject.
    """
    from plugins.installed.crm.chat import post_customer_message
    from plugins.installed.crm.models import ChatThread

    if row.direction != 'in':
        return False
    found = _REF.search(row.subject or '')
    if not found:
        return False
    thread = ChatThread.objects.select_related('customer').filter(reply_ref=found.group(1)).first()
    if thread is None:
        return False
    to = thread.recipient()
    if not to or to.strip().lower() != (row.from_address or '').strip().lower():
        return False
    body = _answer_text(row)
    if not body:
        return False
    post_customer_message(thread, body)
    # Answered in the chat: it does not wait in the inbox as well.
    type(row).objects.filter(pk=row.pk).update(is_read=True, seen_pending=True)
    return True


def seen(thread) -> None:
    """The shopper has the chat open now."""
    from plugins.installed.crm.models import ChatThread

    ChatThread.objects.filter(pk=thread.pk).update(customer_seen_at=timezone.now())
