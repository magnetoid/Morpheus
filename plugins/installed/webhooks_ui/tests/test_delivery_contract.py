"""Webhook signing, retries, event names and replay (v0.219.0).

Retries were 1 s to 30 s apart, so a receiver down for a minute lost the event,
while the docs promised a day. A wait longer than an hour cannot be a Celery
countdown (Redis hands an unacknowledged task out again after its visibility
timeout, and the receiver gets it twice), so a due row is sent by a schedule.
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from core.models import WebhookEndpoint
from core.tasks import dispatch_webhook, verify_webhook
from plugins.installed.webhooks_ui import tasks
from plugins.installed.webhooks_ui.models import WebhookDelivery
from plugins.testing import set_app_settings

SECRET = 'sig' + '-for-tests'


class _Base(TestCase):
    def setUp(self):
        self.endpoint = WebhookEndpoint.objects.create(
            name='ERP', url='https://example.test/hook', secret=SECRET, events=['order.placed']
        )

    def _delivery(self, **kw):
        kw.setdefault('event_name', 'order.placed')
        return WebhookDelivery.objects.create(endpoint=self.endpoint, payload={'id': 1}, **kw)

    def _send(self, delivery, status=200):
        with mock.patch(
            'core.net.outbound_request',
            return_value=SimpleNamespace(status_code=status, text='x'),
        ) as post:
            tasks.deliver_webhook(str(delivery.pk))
        delivery.refresh_from_db()
        return post


class SignatureTests(_Base):
    def _check(self, kwargs):
        headers, body = kwargs['headers'], kwargs['data']
        plain = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        self.assertEqual(headers['X-Morpheus-Signature'], f'sha256={plain}')
        self.assertTrue(verify_webhook(SECRET, body, headers))
        stale = {**headers, 'X-Morpheus-Timestamp': str(int(headers['X-Morpheus-Timestamp']) - 1)}
        self.assertFalse(verify_webhook(SECRET, body, stale))
        self.assertFalse(verify_webhook(SECRET, body + b' ', headers))
        later = timezone.now().timestamp() + 3600
        self.assertFalse(verify_webhook(SECRET, body, headers, now=later))

    def test_the_app_signs_the_time_and_keeps_the_old_signature(self):
        self._check(self._send(self._delivery()).call_args.kwargs)

    def test_core_signs_the_same_way(self):
        with mock.patch(
            'core.net.outbound_request', return_value=SimpleNamespace(status_code=200, text='')
        ) as post:
            dispatch_webhook(self.endpoint.url, SECRET, 'order.placed', {'id': 1})
        self._check(post.call_args.kwargs)


class RetryTests(_Base):
    def test_waits_grow_from_a_minute_to_a_day(self):
        delivery = self._delivery()
        for minutes in (1, 5, 30, 120, 360, 720, 1440):
            before = timezone.now()
            self._send(delivery, status=503)
            self.assertEqual(delivery.status, 'retrying')
            self.assertAlmostEqual(
                (delivery.next_retry_at - before).total_seconds(), minutes * 60, delta=5
            )
        self._send(delivery, status=503)
        self.assertEqual(delivery.status, 'dlq')

    def test_the_merchant_sets_the_waits(self):
        set_app_settings(self, 'webhooks_ui', retry_minutes=[2])
        delivery = self._delivery()
        self._send(delivery, status=500)
        self.assertEqual(delivery.status, 'retrying')
        self._send(delivery, status=500)
        self.assertEqual(delivery.status, 'dlq')

    def test_no_waits_means_one_attempt(self):
        set_app_settings(self, 'webhooks_ui', retry_minutes=[])
        delivery = self._delivery()
        with mock.patch('plugins.installed.webhooks_ui.tasks.tell_staff') as told:
            self._send(delivery, status=500)
        self.assertEqual(told.call_args.args[0], 'webhooks.failed')
        self.assertEqual(delivery.status, 'dlq')

    def test_the_sweep_sends_what_is_due_once(self):
        now = timezone.now()
        due = self._delivery(status='retrying', next_retry_at=now - timedelta(minutes=1))
        self._delivery(status='retrying', next_retry_at=now + timedelta(minutes=5))
        with mock.patch.object(tasks.deliver_webhook, 'delay') as delay:
            self.assertEqual(tasks.send_due_retries(), {'sent': 1})
            self.assertEqual(tasks.send_due_retries(), {'sent': 0})
        delay.assert_called_once_with(str(due.pk))

    def test_a_slow_sweep_leaves_a_row_that_was_put_back_to_wait(self):
        now = timezone.now()
        first, second = (
            self._delivery(status='retrying', next_retry_at=now - timedelta(minutes=m))
            for m in (2, 1)
        )

        def another_sweep_sent_the_second(_pk):
            WebhookDelivery.objects.filter(pk=second.pk).update(
                next_retry_at=now + timedelta(hours=1)
            )

        with mock.patch.object(
            tasks.deliver_webhook, 'delay', side_effect=another_sweep_sent_the_second
        ) as delay:
            self.assertEqual(tasks.send_due_retries(), {'sent': 1})
        delay.assert_called_once_with(str(first.pk))

    def test_a_refused_enqueue_is_tried_again(self):
        now = timezone.now()
        due = self._delivery(status='retrying', next_retry_at=now - timedelta(minutes=1))
        with mock.patch.object(tasks.deliver_webhook, 'delay', side_effect=OSError):
            tasks.send_due_retries()
        due.refresh_from_db()
        self.assertEqual(due.status, 'retrying')


class DashboardTests(_Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(
            get_user_model().objects.create_superuser('w', 'w@x.test', 'pw-for-tests')
        )

    def _save(self, events, pk=None):
        url = f'/dashboard/webhooks/{pk}/edit/' if pk else '/dashboard/webhooks/new/'
        return self.client.post(
            url,
            {'name': 'N', 'url': 'https://example.test/n', 'events': events, 'is_active': 'on'},
        )

    def test_a_misspelt_event_is_refused_with_the_right_name(self):
        response = self._save('order.payed')
        self.assertContains(response, 'order.payed')
        self.assertContains(response, 'order.paid')
        self.assertContains(response, 'https://example.test/n')  # what was typed stays
        self.assertEqual(WebhookEndpoint.objects.count(), 1)

    def test_real_names_and_the_star_are_saved(self):
        self.assertEqual(self._save('order.paid, return.refunded').status_code, 302)
        self.assertEqual(self._save('*').status_code, 302)

    def test_a_name_saved_before_is_kept(self):
        self.endpoint.events = ['old.name']
        self.endpoint.save()
        self.assertEqual(self._save('old.name', self.endpoint.pk).status_code, 302)

    def test_a_dead_delivery_can_be_replayed_and_the_list_filtered(self):
        dead = self._delivery(status='dlq')
        self._delivery(status='delivered', event_name='order.paid')
        page = self.client.get('/dashboard/webhooks/deliveries/?status=dlq')
        self.assertContains(page, f'/dashboard/webhooks/deliveries/{dead.pk}/replay/')
        self.assertEqual([d.pk for d in page.context['deliveries']], [dead.pk])

    def test_replay_all_takes_only_dead_ones_of_the_endpoint(self):
        dead = self._delivery(status='dlq')
        self._delivery(status='delivered')
        other = WebhookEndpoint.objects.create(name='B', url='https://example.test/b')
        WebhookDelivery.objects.create(endpoint=other, event_name='order.paid', status='dlq')
        with mock.patch.object(tasks.deliver_webhook, 'delay') as delay:
            self.client.post(
                '/dashboard/webhooks/deliveries/replay/', {'endpoint': str(self.endpoint.pk)}
            )
        delay.assert_called_once_with(str(dead.pk))

    def test_linda_replays_through_the_same_function(self):
        from core.agents import agent_registry

        dead = self._delivery(status='dlq')
        with mock.patch.object(tasks.deliver_webhook, 'delay') as delay:
            out = agent_registry.get_tool('webhooks.replay').invoke({}).output
        self.assertEqual(out['replayed'], 1)
        delay.assert_called_once_with(str(dead.pk))
