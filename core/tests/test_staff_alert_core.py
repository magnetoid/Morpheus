"""Core's own failures reach the staff bell: an email given up, a failed nightly check."""

from __future__ import annotations

import smtplib
from unittest import mock

from django.test import TestCase

from core.emails.tasks import deliver_email
from core.errors import health


class CoreStaffAlertTests(TestCase):
    def deliver(self, retries):
        with (
            mock.patch(
                'core.emails.tasks.EmailMultiAlternatives.send',
                side_effect=smtplib.SMTPAuthenticationError(535, b'5.7.8 no'),
            ),
            mock.patch('core.emails.tasks.tell_staff') as told,
        ):
            deliver_email.push_request(retries=retries, called_directly=False)
            self.addCleanup(deliver_email.pop_request)
            with self.assertRaises(Exception):  # noqa: B017 — Retry, or the error itself
                deliver_email.run(
                    subject='Your order',
                    text_body='x',
                    html_body='',
                    from_email='shop@example.com',
                    to='customer@example.com',
                )
        return told

    def test_an_email_is_reported_once_after_its_last_try(self):
        self.deliver(0).assert_not_called()
        told = self.deliver(deliver_email.max_retries)
        kind, _title, body = told.call_args.args
        self.assertEqual(kind, 'system.email_failed')
        self.assertIn('refused the sign-in', body)
        self.assertNotIn('customer@example.com', body)

    def test_the_nightly_check_reports_what_failed(self):
        broken = [{'name': 'Uploads can be saved', 'ok': False, 'detail': 'The disk is full.'}]
        with (
            mock.patch.object(health, 'run_checks', return_value=broken),
            mock.patch('core.staff_alerts.tell_staff') as told,
        ):
            health.run_and_report()
        self.assertEqual(told.call_args.args[0], 'system.health')
        self.assertIn('The disk is full.', told.call_args.args[2])
        with (
            mock.patch.object(health, 'run_checks', return_value=[{'name': 'x', 'ok': True}]),
            mock.patch('core.staff_alerts.tell_staff') as told,
        ):
            health.run_and_report()
        told.assert_not_called()
