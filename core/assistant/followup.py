"""An answer of Linda's that nobody saw is emailed to whoever asked.

A turn runs to its end when its reader leaves (``runtime._finish_unwatched``),
and its answer is stored in the chat. A chat counts as seen when its stream sent
every event to the browser, or when its owner opens it (the page or the
widget's history). An answer stored after that waits ``DELAY_MINUTES``, then is
emailed once, while the janus setting ``email_unseen_answers`` is on.
Automations are never emailed: their chats are reports nobody asked for live.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

logger = logging.getLogger('morpheus.assistant.followup')

DELAY_MINUTES = 10
#: An answer older than this is never emailed, so switching the setting on does
#: not mail old chats.
MAX_LATE = timedelta(days=1)
#: An email still unsent this long after it was queued was lost on the way (a
#: refused enqueue is only logged), so the next sweep sends it again.
QUEUED_FOR = timedelta(hours=1)
_TAG = 'linda-answer'


def seen(conversation_key: str) -> None:
    """Its owner has the chat on screen now."""
    from core.assistant.models import AssistantConversation

    try:
        AssistantConversation.objects.filter(key=conversation_key).update(seen_at=timezone.now())
    except Exception:  # noqa: BLE001 — a missed mark only means one more email
        logger.debug('assistant.followup: seen mark failed', exc_info=True)


def chat_url(conversation) -> str:
    from core.utils.site import site_base_url

    return f'{site_base_url()}/dashboard/assistant/?c={conversation.pk}'


def email_unseen_answers(now=None) -> int:
    """Email each staff member Linda's answers they left unseen; how many went."""
    from core.assistant import janus_settings
    from core.assistant.gates import is_automation_key
    from core.assistant.models import AssistantConversation, AssistantMessage
    from core.email import smtp_configured

    # Without a mail server the store's email is only logged: claiming an answer
    # then would lose it.
    if not janus_settings.email_unseen_answers() or not smtp_configured():
        return 0
    now = now or timezone.now()
    due = now - timedelta(minutes=DELAY_MINUTES)
    oldest = now - MAX_LATE
    conversations = AssistantConversation.objects.filter(
        user__is_staff=True,
        user__is_active=True,
        messages__role='assistant',
        messages__created_at__lte=due,
        messages__created_at__gte=oldest,
    ).distinct()
    sent = 0
    for conv in conversations.select_related('user'):
        queued = conv.email_queued_at
        if is_automation_key(conv.key) or not conv.user.email:
            continue
        if queued and queued > now - QUEUED_FOR:
            continue
        since = max(t for t in (conv.seen_at, conv.emailed_at, oldest) if t)
        answer = (
            AssistantMessage.objects.filter(
                conversation=conv, role='assistant', created_at__gt=since, created_at__lte=due
            )
            .exclude(content='')
            .order_by('-created_at')
            .first()
        )
        if answer is None:
            continue
        # Claimed first, so overlapping runs email it once; ``emailed_at`` moves
        # only once the email is sent (on_email_delivered).
        claim = AssistantConversation.objects.filter(pk=conv.pk)
        claim = (
            claim.filter(email_queued_at=queued)
            if queued
            else claim.filter(email_queued_at__isnull=True)
        )
        if not claim.update(email_queued_at=now, email_queued_through=answer.created_at):
            continue
        question = (
            AssistantMessage.objects.filter(
                conversation=conv, role='user', created_at__lte=answer.created_at
            )
            .order_by('-created_at')
            .values_list('content', flat=True)
            .first()
        )
        try:
            from core.emails import send_templated_email

            send_templated_email(
                'linda_answer',
                to=conv.user.email,
                subject='Linda answered your question',
                ctx={
                    'question': (question or '')[:500],
                    'answer': answer.content,
                    'url': chat_url(conv),
                },
                tag=f'{_TAG}:{conv.pk}:{now.isoformat()}',
            )
        except Exception as e:  # noqa: BLE001 — drop the claim; the next run tries again
            logger.warning('assistant.followup: chat %s not emailed: %s', conv.pk, e)
            AssistantConversation.objects.filter(pk=conv.pk, email_queued_at=now).update(
                email_queued_at=None, email_queued_through=None
            )
            continue
        sent += 1
    return sent


def on_email_delivered(tag='', **kwargs) -> None:
    """EMAIL_DELIVERED: an answer email went out, so its answer counts as emailed."""
    from datetime import datetime

    from django.db.models import F

    from core.assistant.models import AssistantConversation

    if not tag.startswith(f'{_TAG}:'):
        return
    try:
        _, pk, queued_at = tag.split(':', 2)
        queued_at = datetime.fromisoformat(queued_at)
    except ValueError:
        logger.warning('assistant.followup: unreadable delivery tag %s', tag)
        return
    AssistantConversation.objects.filter(pk=pk, email_queued_at=queued_at).update(
        emailed_at=F('email_queued_through'), email_queued_at=None, email_queued_through=None
    )
