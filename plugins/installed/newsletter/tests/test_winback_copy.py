"""The win-back email is the store's, not a bookshop's (v0.238.5): its subject
said "We saved some books for you" on every store."""

from __future__ import annotations

from django.core import mail
from django.test import TestCase, override_settings

from plugins.installed.customers.models import Customer
from plugins.installed.newsletter.models import NewsletterSubscriber
from plugins.installed.newsletter.tasks import send_winback


@override_settings(DEFAULT_FROM_EMAIL='store@example.test')
class WinbackCopyTests(TestCase):
    def test_no_book_words_on_a_store_that_sells_anything(self):
        customer = Customer.objects.create_user(
            email='back@example.test', username='wb', password='x', first_name='Ana'
        )
        NewsletterSubscriber.objects.create(email='back@example.test', status='confirmed')
        self.assertTrue(send_winback(customer))
        message = mail.outbox[0]
        html = message.alternatives[0][0] if message.alternatives else ''
        for text in (message.subject, message.body, html):
            lowered = text.lower()
            for word in ('book', 'shelves', 'reading', 'dot books'):
                self.assertNotIn(word, lowered)
