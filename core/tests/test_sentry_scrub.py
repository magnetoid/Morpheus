"""What leaves the store for Sentry says what broke, not who was visiting (v0.241.0)."""

from __future__ import annotations

from django.test import SimpleTestCase

from core.sentry import _before_send


class ScrubTests(SimpleTestCase):
    def test_an_error_report_names_no_visitor(self):
        event = _before_send(
            {
                'request': {
                    'url': 'https://shop.test/search/?q=ann@shop.test',
                    'query_string': 'q=ann@shop.test',
                    'headers': {
                        'X-Forwarded-For': '203.0.113.7',
                        'CF-Connecting-IP': '203.0.113.7',
                        'Referer': 'https://shop.test/?email=ann@shop.test',
                        'X-Cart-Token': 'signed',
                        'Accept': 'text/html',
                    },
                    'env': {'REMOTE_ADDR': '203.0.113.7', 'SERVER_NAME': 'web'},
                }
            },
            {},
        )
        sent = str(event)
        for private in ('203.0.113.7', 'ann@shop.test', 'signed'):
            self.assertNotIn(private, sent)
        self.assertEqual(event['request']['url'], 'https://shop.test/search/')
        self.assertEqual(event['request']['headers']['Accept'], 'text/html')

    def test_an_event_without_a_request_still_goes(self):
        self.assertEqual(_before_send({'message': 'm'}, {})['message'], 'm')
