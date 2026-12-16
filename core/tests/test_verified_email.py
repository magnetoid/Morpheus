"""A confirmed email address is kept per address (core/auth/verified.py)."""

from __future__ import annotations

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.auth import verified
from core.auth.services import issue_otp


class VerifiedEmailTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            email='ana@acme.example', username='ana', password='x'
        )

    def test_signing_up_confirms_nothing(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email, verified=False)
        self.assertFalse(verified.is_verified(self.user))

    def test_it_follows_the_address(self):
        verified.record(self.user, 'ANA@acme.example')
        self.assertTrue(verified.is_verified(self.user))
        self.user.email = 'else@acme.example'
        self.assertFalse(verified.is_verified(self.user))

    def test_recording_twice_is_one_row(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email, verified=False)
        verified.record(self.user, self.user.email)
        verified.record(self.user, self.user.email)
        self.assertEqual(EmailAddress.objects.filter(verified=True).count(), 1)

    def test_signing_in_with_an_emailed_code_confirms_it(self):
        code, _ = issue_otp(self.user.email)
        session = self.client.session
        session['morph_otp_email'] = self.user.email
        session.save()
        self.client.post(reverse('core_auth:otp_verify'), {'code': code})
        self.assertTrue(verified.is_verified(self.user))
