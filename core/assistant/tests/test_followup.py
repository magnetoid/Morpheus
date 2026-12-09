"""An answer of Linda's that its asker left before seeing is emailed to them."""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from core.assistant import followup
from core.assistant.models import AssistantConversation, AssistantMessage
from plugins.testing import set_app_settings


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', EMAIL_HOST='smtp.store.test'
)
class UnseenAnswerTests(TestCase):
    def setUp(self):
        set_app_settings(self, 'janus', email_unseen_answers=True)
        self.staff = get_user_model().objects.create_user(
            username='m', email='m@example.test', is_staff=True
        )
        self.chat = AssistantConversation.objects.create(
            key=f'user:{self.staff.pk}:chat:abc', user=self.staff, title='Sales'
        )
        self.now = timezone.now()
        self.say('user', 'How did we do last week?', minutes_ago=20)

    def say(self, role, text, minutes_ago=15):
        row = AssistantMessage.objects.create(conversation=self.chat, role=role, content=text)
        AssistantMessage.objects.filter(pk=row.pk).update(
            created_at=self.now - timedelta(minutes=minutes_ago)
        )

    def sweep(self, now=None):
        return followup.email_unseen_answers(now=now or self.now)

    def test_an_unseen_answer_is_emailed_once(self):
        self.say('assistant', 'Sales were up 12%.')
        self.assertEqual(self.sweep(), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['m@example.test'])
        self.assertIn('Sales were up 12%.', sent.body)
        self.assertIn('How did we do last week?', sent.body)
        self.assertIn(f'/dashboard/assistant/?c={self.chat.pk}', sent.body)
        self.assertEqual(self.sweep(), 0)

    def test_off_nothing_is_emailed(self):
        set_app_settings(self, 'janus', email_unseen_answers=False)
        self.say('assistant', 'Sales were up 12%.')
        self.assertEqual(self.sweep(), 0)

    def test_a_seen_answer_is_not_emailed(self):
        self.say('assistant', 'Sales were up 12%.')
        followup.seen(self.chat.key)
        self.assertEqual(self.sweep(now=self.now + timedelta(minutes=1)), 0)

    def test_an_answer_waits_its_minutes(self):
        self.say('assistant', 'Sales were up 12%.', minutes_ago=3)
        self.assertEqual(self.sweep(), 0)

    def test_old_answers_are_never_mailed(self):
        self.say('assistant', 'Sales were up 12%.', minutes_ago=60 * 30)
        self.assertEqual(self.sweep(), 0)

    def test_an_automation_is_never_emailed(self):
        AssistantConversation.objects.filter(pk=self.chat.pk).update(
            key=f'user:{self.staff.pk}:auto:1'
        )
        self.say('assistant', 'Nightly report.')
        self.assertEqual(self.sweep(), 0)

    @override_settings(EMAIL_HOST='')
    def test_without_a_mail_server_nothing_is_claimed(self):
        self.say('assistant', 'Sales were up 12%.')
        self.assertEqual(self.sweep(), 0)
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.emailed_at)

    def test_an_email_lost_before_sending_is_sent_again_an_hour_later(self):
        self.say('assistant', 'Sales were up 12%.')
        with mock.patch('core.emails.tasks.deliver_email.delay', side_effect=OSError('broker')):
            self.sweep()
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(self.sweep(now=self.now + timedelta(minutes=30)), 0)
        self.assertEqual(self.sweep(now=self.now + timedelta(minutes=61)), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_a_failed_send_is_tried_again(self):
        self.say('assistant', 'Sales were up 12%.')
        with mock.patch('core.emails.send_templated_email', side_effect=OSError('down')):
            self.assertEqual(self.sweep(), 0)
        self.assertEqual(self.sweep(), 1)


class SeenMarkTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(
            username='m', email='m@example.test', is_staff=True
        )
        self.chat = AssistantConversation.objects.create(
            key=f'user:{self.staff.pk}:chat:abc', user=self.staff
        )
        self.client.force_login(self.staff)

    def test_opening_the_chat_counts_as_seen(self):
        self.client.get(f'/dashboard/assistant/?c={self.chat.pk}')
        self.chat.refresh_from_db()
        self.assertIsNotNone(self.chat.seen_at)

    def test_its_history_on_screen_counts_as_seen(self):
        self.client.get(f'/dashboard/assistant/history/?conversation={self.chat.pk}&seen=1')
        self.chat.refresh_from_db()
        self.assertIsNotNone(self.chat.seen_at)

    def test_its_history_in_a_hidden_tab_does_not(self):
        self.client.get(f'/dashboard/assistant/history/?conversation={self.chat.pk}')
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.seen_at)

    def test_a_stream_read_to_its_end_does_not_count_by_itself(self):
        # The widget may be closed while it reads; the page says when it is shown.
        def turn(**kwargs):
            yield {'type': 'assistant_text', 'text': 'Hi'}

        with mock.patch('core.assistant.views.Assistant.stream', side_effect=turn):
            response = self.client.post(
                '/dashboard/assistant/stream/', {'message': 'hi', 'conversation': self.chat.pk}
            )
            b''.join(response.streaming_content)
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.seen_at)

    def test_a_stream_left_part_way_is_not(self):
        def turn(**kwargs):
            yield {'type': 'assistant_text', 'text': 'Hi'}
            yield {'type': 'assistant_text', 'text': 'there'}

        with mock.patch('core.assistant.views.Assistant.stream', side_effect=turn):
            response = self.client.post(
                '/dashboard/assistant/stream/', {'message': 'hi', 'conversation': self.chat.pk}
            )
            stream = iter(response.streaming_content)
            next(stream)
            response.close()
        self.chat.refresh_from_db()
        self.assertIsNone(self.chat.seen_at)
