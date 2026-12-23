"""A customer token signs a shopper in to GraphQL without a cookie (R12, v0.234.0).

It names the customer and the token version stored on them, lasts 30 days, and stops
working once they sign out. It is never issued to or accepted for staff: a token user
would pass every ``is_staff`` check.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from core.auth import customer_tokens


class CustomerTokenTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='ana@example.com', email='ana@example.com'
        )

    def test_a_token_names_its_customer(self):
        token = customer_tokens.issue(self.user)
        self.assertEqual(customer_tokens.user_for(token), self.user)

    def test_an_edited_or_empty_token_names_nobody(self):
        token = customer_tokens.issue(self.user)
        for bad in ('', 'x', token[:-2] + 'zz', token + 'a', None):
            self.assertIsNone(customer_tokens.user_for(bad), repr(bad))

    def test_signing_out_ends_every_token(self):
        token = customer_tokens.issue(self.user)
        customer_tokens.revoke(self.user)
        self.assertIsNone(customer_tokens.user_for(token))
        self.assertEqual(customer_tokens.user_for(customer_tokens.issue(self.user)), self.user)

    def test_a_token_expires_after_thirty_days(self):
        token = customer_tokens.issue(self.user)
        later = customer_tokens.MAX_AGE + timedelta(minutes=1)
        with patch(
            'django.core.signing.time.time',
            return_value=__import__('time').time() + later.total_seconds(),
        ):
            self.assertIsNone(customer_tokens.user_for(token))

    def test_staff_get_no_token_and_their_old_one_stops_working(self):
        token = customer_tokens.issue(self.user)
        self.user.is_staff = True
        self.user.save(update_fields=['is_staff'])
        self.assertIsNone(customer_tokens.user_for(token))
        with self.assertRaises(customer_tokens.NotForStaff):
            customer_tokens.issue(self.user)

    def test_an_inactive_account_is_refused(self):
        token = customer_tokens.issue(self.user)
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        self.assertIsNone(customer_tokens.user_for(token))
