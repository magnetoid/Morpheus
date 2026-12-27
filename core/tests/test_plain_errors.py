"""An exception never reaches a dashboard page as itself (core/plain_errors.py)."""

from __future__ import annotations

import pathlib
import re
import smtplib
import socket
import ssl
from unittest import mock

import requests
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, OperationalError
from django.test import SimpleTestCase

from core.agents.guardrails import AIPaused
from core.plain_errors import explain


class ExplainTests(SimpleTestCase):
    def said(self, exc, **kw):
        with self.assertLogs('morpheus.plain_errors', 'WARNING') as logs:
            text = explain(exc, 'Could not save the region', **kw)
        return text, logs.records[0].levelname

    def test_a_known_failure_says_what_to_do(self):
        cases = (
            (IntegrityError('duplicate key value violates unique constraint "x"'), 'already one'),
            (IntegrityError('UNIQUE constraint failed: tax.name'), 'already one'),
            (IntegrityError('violates foreign key constraint'), 'linked to'),
            (requests.ConnectionError('HTTPSConnectionPool(host=…)'), "didn't answer"),
            (ConnectionRefusedError(61, 'Connection refused'), "didn't answer"),
            (smtplib.SMTPAuthenticationError(535, b'5.7.8 bad'), 'refused the sign-in'),
            (socket.gaierror(8, 'nodename nor servname provided'), 'could not be found'),
            (ssl.SSLError(1, 'WRONG_VERSION_NUMBER'), 'secure connection'),
            (requests.HTTPError('401', response=mock.Mock(status_code=401)), 'refused the key'),
            (ObjectDoesNotExist('Zone matching query does not exist.'), 'no longer there'),
            (ValidationError('Pick a country.'), 'Pick a country'),
            (AIPaused('AI is switched off for this store.'), 'AI is switched off'),
        )
        for exc, expected in cases:
            with self.subTest(exc=exc):
                text, level = self.said(exc)
                self.assertTrue(text.startswith('Could not save the region: '), text)
                self.assertIn(expected, text)
                self.assertTrue(text.endswith('.') and not text.endswith('..'))
                self.assertEqual(level, 'WARNING')

    def test_an_unknown_failure_hides_its_text_and_is_logged_as_an_error(self):
        for exc in (
            KeyError('amount'),
            ValueError("invalid literal for int() with base 10: 'abc'"),
            OperationalError('server closed the connection unexpectedly'),
        ):
            with self.subTest(exc=exc):
                text, level = self.said(exc)
                self.assertIn('details are in the error log', text)
                self.assertNotIn(str(exc), text)
                self.assertEqual(level, 'ERROR')

    def test_a_service_may_vouch_for_its_own_sentences(self):
        text, _ = self.said(ValueError('Choose a country.'), say=(ValueError,))
        self.assertEqual(text, 'Could not save the region: Choose a country.')

    def test_no_dashboard_message_prints_an_exception_after_catching_everything(self):
        """`except Exception as e: messages.error(request, f'…{e}')` is the bug itself."""
        caught = re.compile(
            r'except Exception as (\w+):[^\n]*\n(?:[ \t]+[^\n]*\n){0,3}?'
            r'[ \t]+(?:messages\.\w+\(request, |error = |return \(\'\', )f?[^\n]*(?:\{\1(?:!r)?\}|str\(\1\))'
        )
        found = [
            f'{path.relative_to(settings.BASE_DIR)}: {m.group(0).strip().splitlines()[-1].strip()}'
            for path in pathlib.Path(settings.BASE_DIR, 'plugins/installed').rglob('*.py')
            if '/tests/' not in str(path)
            for m in caught.finditer(path.read_text())
            if 'messages.' in m.group(0) or 'views' in path.name or 'views_split' in str(path)
        ]
        self.assertEqual(found, [], 'say it with core.plain_errors.explain')
