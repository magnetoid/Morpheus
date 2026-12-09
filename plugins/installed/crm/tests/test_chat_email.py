"""Support chat by email: asking for an email, emailing an unseen reply, and taking
the shopper's answer by email back into the chat."""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from plugins.installed.crm import chat_email
from plugins.installed.crm.chat import post_staff_reply
from plugins.installed.crm.inbox import _import
from plugins.installed.crm.models import ChatMessage, ChatThread, MailAccount, MailMessage
from plugins.testing import set_app_settings

SEND = '/support/chat/send/'


class AskForEmailTests(TestCase):
    def test_off_a_chat_starts_without_one(self):
        self.assertEqual(Client().post(SEND, {'message': 'hi'}).status_code, 200)

    def test_on_a_first_message_without_an_email_is_refused(self):
        set_app_settings(self, 'crm', chat_require_email=True)
        r = Client().post(SEND, {'message': 'hi'})
        self.assertEqual((r.status_code, r.json()['code']), (400, 'email'))
        self.assertFalse(ChatThread.objects.exists())

    def test_on_a_first_message_with_one_starts_the_chat(self):
        set_app_settings(self, 'crm', chat_require_email=True)
        r = Client().post(SEND, {'message': 'hi', 'email': 'a@example.test'})
        self.assertEqual(ChatThread.objects.get(pk=r.json()['thread']).email, 'a@example.test')

    def test_later_messages_need_none(self):
        set_app_settings(self, 'crm', chat_require_email=True)
        c = Client()
        tid = c.post(SEND, {'message': 'hi', 'email': 'a@example.test'}).json()['thread']
        self.assertEqual(c.post(SEND, {'message': 'more', 'thread': tid}).status_code, 200)

    def test_a_signed_in_shopper_is_never_asked(self):
        set_app_settings(self, 'crm', chat_require_email=True)
        c = Client()
        c.force_login(get_user_model().objects.create_user(username='s', email='s@example.test'))
        self.assertEqual(c.post(SEND, {'message': 'hi'}).status_code, 200)

    def test_a_malformed_address_is_refused(self):
        r = Client().post(SEND, {'message': 'hi', 'email': 'not an email'})
        self.assertEqual(r.status_code, 400)

    def test_an_email_given_later_is_kept(self):
        c = Client()
        tid = c.post(SEND, {'message': 'hi'}).json()['thread']
        c.post(SEND, {'message': 'reach me', 'thread': tid, 'email': 'b@example.test'})
        self.assertEqual(ChatThread.objects.get(pk=tid).email, 'b@example.test')

    def test_a_worker_follows_a_switch_made_elsewhere(self):
        from plugins.models import PluginConfig
        from plugins.registry import app_registry

        app = app_registry.get('crm')
        app.invalidate_config_cache()
        self.assertFalse(chat_email.require_email(fresh=False))
        # Another process saves the switch; this one only sees its own cache.
        row = PluginConfig.objects.get(plugin_name='crm')
        row.config['chat_require_email'] = True
        row.save()
        with mock.patch('plugins.base.time.monotonic', return_value=10**9):
            self.assertTrue(chat_email.require_email(fresh=False))

    def test_the_widget_says_it_asks(self):
        set_app_settings(self, 'crm', chat_require_email=True)
        self.assertContains(Client().get('/'), 'data-require-email="1"')


class _Chat(TestCase):
    def setUp(self):
        set_app_settings(self, 'crm', chat_email_replies_after_minutes=5)
        self.thread = ChatThread.objects.create(email='shopper@example.test')
        ChatMessage.objects.create(thread=self.thread, sender='customer', body='Do you ship?')
        self.now = timezone.now()

    def reply(self, body='Yes, worldwide.', minutes_ago=10):
        msg = post_staff_reply(self.thread, body)
        ChatMessage.objects.filter(pk=msg.pk).update(
            created_at=self.now - timedelta(minutes=minutes_ago)
        )
        return msg

    def sweep(self, now=None):
        return chat_email.email_unseen_replies(now=now or self.now)


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', EMAIL_HOST='smtp.store.test'
)
class UnseenReplyTests(_Chat):
    def test_an_unseen_reply_is_emailed_once_with_a_link_back(self):
        self.reply()
        self.assertEqual(self.sweep(), 1)
        self.assertEqual(len(mail.outbox), 1)
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ['shopper@example.test'])
        self.assertIn('Yes, worldwide.', sent.body)
        # The link opens the chat but names none: whoever held it could read it.
        self.assertIn('/?support_chat=1', sent.body)
        self.assertNotIn(str(self.thread.pk), sent.body)
        self.assertEqual(self.sweep(), 0)

    @override_settings(EMAIL_HOST='')
    def test_without_a_mail_server_nothing_is_claimed(self):
        self.reply()
        self.assertEqual(self.sweep(), 0)
        self.thread.refresh_from_db()
        self.assertIsNone(self.thread.emailed_through)

    def test_the_longest_wait_still_sends(self):
        set_app_settings(self, 'crm', chat_email_replies_after_minutes=1380)
        self.reply(minutes_ago=1381)
        self.assertEqual(self.sweep(), 1)

    def test_off_nothing_is_emailed(self):
        set_app_settings(self, 'crm', chat_email_replies_after_minutes=0)
        self.reply()
        self.assertEqual(self.sweep(), 0)

    def test_a_reply_waits_its_minutes(self):
        self.reply(minutes_ago=2)
        self.assertEqual(self.sweep(), 0)

    def test_a_reply_the_shopper_saw_is_not_emailed(self):
        self.reply()
        ChatThread.objects.filter(pk=self.thread.pk).update(customer_seen_at=self.now)
        self.assertEqual(self.sweep(), 0)

    def test_the_open_chat_counts_as_seen(self):
        self.reply(minutes_ago=0)
        Client().get(f'/support/chat/poll/?thread={self.thread.pk}')
        self.assertEqual(self.sweep(now=self.now + timedelta(minutes=10)), 0)

    def test_an_old_backlog_is_never_mailed(self):
        self.reply(minutes_ago=60 * 30)
        self.assertEqual(self.sweep(), 0)

    def test_a_chat_without_an_address_is_skipped(self):
        ChatThread.objects.filter(pk=self.thread.pk).update(email='')
        self.reply()
        self.assertEqual(self.sweep(), 0)

    def test_a_signed_in_shopper_gets_it_at_their_account_email(self):
        user = get_user_model().objects.create_user(username='u', email='u@example.test')
        ChatThread.objects.filter(pk=self.thread.pk).update(customer=user, email='')
        self.reply()
        self.sweep()
        self.assertEqual(mail.outbox[0].to, ['u@example.test'])

    def test_an_email_lost_before_sending_is_sent_again_an_hour_later(self):
        self.reply()
        with mock.patch('core.emails.tasks.deliver_email.delay', side_effect=OSError('broker')):
            self.sweep()
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(self.sweep(now=self.now + timedelta(minutes=30)), 0)
        self.assertEqual(self.sweep(now=self.now + timedelta(minutes=61)), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_nothing_is_sent_while_the_app_is_off(self):
        from plugins.registry import app_registry

        self.reply()
        with mock.patch.object(app_registry, 'is_active', side_effect=lambda name: name != 'crm'):
            self.assertEqual(self.sweep(), 0)

    def test_a_failed_send_is_tried_again(self):
        self.reply()
        with mock.patch.object(chat_email, '_send', side_effect=OSError('down')):
            self.assertEqual(self.sweep(), 0)
        self.assertEqual(self.sweep(), 1)


class MailboxTests(_Chat):
    def setUp(self):
        super().setUp()
        self.box = MailAccount.objects.create(
            label='Support',
            email_address='help@store.test',
            imap_host='imap.store.test',
            imap_username='u',
            imap_password='p',
            smtp_host='smtp.store.test',
            smtp_username='u',
            smtp_password='p',
        )

    def test_with_a_mailbox_it_is_sent_from_it_and_names_the_chat(self):
        self.reply()
        with mock.patch('plugins.installed.crm.inbox.smtplib.SMTP_SSL') as smtp:
            self.sweep()
        smtp.return_value.sendmail.assert_called_once()
        out = MailMessage.objects.get(direction='out')
        self.thread.refresh_from_db()
        self.assertIn(f'[#chat-{self.thread.reply_ref}]', out.subject)
        self.assertIn('Reply to this email', out.body_text)

    def _answer(
        self, sender='shopper@example.test', subject=None, body='Great, thanks!', quote=None
    ):
        tag = chat_email.subject_tag(self.thread)
        quote = 'On Mon, Store wrote:\r\n> Yes, worldwide.' if quote is None else quote
        raw = (
            f'From: Shopper <{sender}>\r\nTo: help@store.test\r\n'
            f'Subject: {subject or "Re: Store: a reply to your message " + tag}\r\n'
            f'Message-ID: <a{ChatMessage.objects.count()}@x>\r\n'
            'Content-Type: text/plain; charset=utf-8\r\n\r\n'
            f'{body}\r\n\r\n{quote}\r\n'
        ).encode()
        _import(self.box, raw, 1, 'INBOX', set(), 'in')

    def last(self):
        return self.thread.messages.order_by('-created_at').first().body

    def test_an_outlook_quote_is_left_out(self):
        self._answer(quote='From: Store <help@store.test>\r\nSent: Monday\r\nYes, worldwide.')
        self.assertEqual(self.last(), 'Great, thanks!')

    def test_a_quote_in_serbian_is_left_out(self):
        self._answer(quote='Pon, 8. dec, Store je napisao:\r\nYes, worldwide.')
        self.assertEqual(self.last(), 'Great, thanks!')

    def test_our_own_email_quoted_unmarked_is_left_out(self):
        self._answer(quote='Yes, worldwide.\r\n\r\nReply to this email to answer, or continue')
        self.assertEqual(self.last(), 'Great, thanks!\n\nYes, worldwide.')

    def test_an_html_only_answer_keeps_no_styles(self):
        from plugins.installed.crm.models import MailMessage as Row

        row = Row(
            direction='in',
            subject=chat_email.subject_tag(self.thread),
            from_address='shopper@example.test',
            body_html='<html><head><style>p{color:red}</style></head><body><p>Thanks!</p></body></html>',
        )
        self.assertEqual(chat_email._answer_text(row), 'Thanks!')

    def test_an_answer_by_email_joins_the_chat_without_the_quote(self):
        self._answer()
        last = self.thread.messages.order_by('-created_at').first()
        self.assertEqual((last.sender, last.body), ('customer', 'Great, thanks!'))
        self.assertTrue(MailMessage.objects.get(direction='in').is_read)

    def test_someone_else_cannot_write_into_a_chat(self):
        self._answer(sender='stranger@evil.test', body='Injected')
        self.assertFalse(self.thread.messages.filter(body__contains='Injected').exists())
        self.assertFalse(MailMessage.objects.get(direction='in').is_read)

    def test_a_mail_naming_no_chat_stays_in_the_inbox(self):
        self._answer(subject='Hello')
        self.assertEqual(self.thread.messages.count(), 1)
