"""The daily summary: once a day, at its hour, with the store's own numbers."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from core.hooks import MorpheusEvents, hook_registry
from core.models import StoreSettings
from core.today import item
from plugins.installed.notifications_center import services, summary
from plugins.installed.notifications_center.models import Notification
from plugins.models import PluginConfig
from plugins.registry import app_registry

TZ = ZoneInfo('Europe/Belgrade')


class DailySummaryTests(TestCase):
    def setUp(self):
        self.plugin = app_registry.get('notifications_center')
        self.addCleanup(self.plugin.invalidate_config_cache)
        StoreSettings.objects.update_or_create(
            pk=getattr(StoreSettings.objects.first(), 'pk', None) or 1,
            defaults={'store_name': 'Dot', 'timezone': 'Europe/Belgrade'},
        )
        self.owner = get_user_model().objects.create_superuser(
            username='o@example.com', email='o@example.com', password='x'
        )
        self.eight = timezone.now().astimezone(TZ).replace(hour=8, minute=5)

    def configure(self, **values):
        for key, value in {'daily_summary': True, **values}.items():
            self.plugin.set_config(key, value)

    def send(self, now):
        with self.captureOnCommitCallbacks(execute=True):
            return summary.send_if_due(now)

    def test_off_until_switched_on(self):
        self.assertEqual(self.send(self.eight), 0)
        self.assertEqual(mail.outbox, [])

    def test_sent_once_a_day_to_the_owners(self):
        self.configure()
        self.assertEqual(self.send(self.eight), 1)
        self.assertEqual(self.send(self.eight + timedelta(minutes=15)), 0)
        self.assertEqual(self.send(self.eight + timedelta(days=1)), 1)
        self.assertEqual(mail.outbox[0].to, ['o@example.com'])
        yesterday = (self.eight - timedelta(days=1)).strftime('%A')
        self.assertIn(yesterday, mail.outbox[0].subject)

    def test_only_at_its_hour_on_the_stores_clock(self):
        self.configure(daily_summary_hour=8)
        self.assertEqual(self.send(self.eight.replace(hour=7)), 0)
        self.assertEqual(self.send(self.eight.replace(hour=15)), 0)
        # A deploy at eight: it goes out a little late, not never.
        self.assertEqual(self.send(self.eight.replace(hour=10)), 1)

    def test_goes_to_the_named_addresses(self):
        self.configure(daily_summary_emails='a@example.com, b@example.com, nonsense')
        self.assertEqual(self.send(self.eight), 2)
        self.assertEqual([m.to for m in mail.outbox], [['a@example.com'], ['b@example.com']])

    def test_an_email_the_queue_refused_is_sent_at_the_next_run_and_only_it(self):
        self.configure(daily_summary_emails='a@example.com, b@example.com')
        from core.emails.tasks import deliver_email

        real = deliver_email.delay

        def down_for_b(**kwargs):
            if kwargs['to'] == 'b@example.com':
                raise ConnectionError('no broker')
            return real(**kwargs)

        with patch.object(deliver_email, 'delay', side_effect=down_for_b):
            self.assertEqual(self.send(self.eight), 1)
        self.assertEqual(self.send(self.eight + timedelta(minutes=15)), 1)
        self.assertEqual(self.send(self.eight + timedelta(minutes=30)), 0)
        self.assertEqual([m.to for m in mail.outbox], [['a@example.com'], ['b@example.com']])

    @override_settings(ERROR_ALERT_EMAILS='developer@example.net')
    def test_sales_figures_never_default_to_the_error_contacts(self):
        self.assertEqual(summary.recipients(''), ['o@example.com'])

    def test_the_preview_shows_only_what_the_role_may_open(self):
        services.notify_all_staff(kind='orders.refund_failed', title='Refund', subject='1')
        services.notify_all_staff(kind='system.health', title='Nightly', subject='1')
        no_orders = lambda user: lambda cap: cap == 'system.read'  # noqa: E731
        with patch.object(summary, 'viewer', no_orders), patch('core.authz.viewer', no_orders):
            data = summary.build(user=self.owner)
        self.assertEqual([p['title'] for p in data['problems']], ['Nightly'])
        self.assertEqual((data['numbers'], data['waiting']), ([], []))

    def test_a_settings_save_keeps_the_day_it_was_sent(self):
        self.configure()
        self.send(self.eight)
        self.plugin.set_config('daily_summary_hour', 9)
        row = PluginConfig.objects.get(plugin_name='notifications_center')
        self.assertIn('daily_summary_sent', row.config)

    def test_yesterday_is_the_stores_day(self):
        # Half past midnight in Belgrade is still the day before in UTC.
        day = summary._yesterday(datetime(2026, 7, 2, 0, 30, tzinfo=TZ))
        self.assertEqual(
            (day.start.isoformat(), day.end.isoformat()),
            ('2026-07-01T00:00:00+02:00', '2026-07-02T00:00:00+02:00'),
        )

    def test_it_says_what_waits_and_what_failed(self):
        def waiting(value, **kwargs):
            value.append(
                item(
                    't.x',
                    'orders to ship',
                    3,
                    '/dashboard/orders/?todo=to_ship',
                    capability='orders.read',
                )
            )
            return value

        hook_registry.register(MorpheusEvents.DASHBOARD_TODAY, waiting, priority=1)
        self.addCleanup(hook_registry.unregister, MorpheusEvents.DASHBOARD_TODAY, waiting)
        get_user_model().objects.create_user(
            username='s@example.com', email='s@example.com', password='x', is_staff=True
        )
        services.notify_all_staff(
            kind='system.backup_failed',
            title='The nightly backup failed',
            action_url='/dashboard/errors/',
            subject='nightly',
        )
        services.notify_all_staff(kind='orders.new', title='New order #9')
        self.configure()
        self.send(timezone.now().astimezone(TZ).replace(hour=8, minute=5))
        data = summary.build()
        self.assertEqual([p['title'] for p in data['problems']], ['The nightly backup failed'])
        self.assertTrue(data['problems'][0]['url'].startswith('http'))
        self.assertIn('Total sales', [n['label'] for n in data['numbers']])
        html = mail.outbox[0].alternatives[0][0]
        for text in ('3 orders to ship', 'The nightly backup failed', 'Total sales'):
            self.assertIn(text, html)
            self.assertIn(text, mail.outbox[0].body)

    def test_a_snoozed_failure_is_not_news_again_each_morning(self):
        services.notify_all_staff(kind='system.health', title='Old', subject='nightly')
        n = Notification.objects.get()
        n.occurrences[0]['at'] = (timezone.now() - timedelta(days=3)).isoformat()
        n.save()
        services.apply(n, 'snooze', until='week')
        self.assertEqual(summary.build()['problems'], [])

    def test_switched_off_with_the_app(self):
        self.configure()
        with patch.object(type(app_registry), 'is_active', return_value=False):
            self.assertEqual(self.send(self.eight), 0)

    def test_the_settings_page_shows_it_and_the_preview_opens(self):
        self.client.force_login(self.owner)
        page = self.client.get('/dashboard/notifications/preferences/')
        self.assertContains(page, 'Daily summary by email')
        self.assertContains(self.client.get('/dashboard/notifications/summary/'), 'Waiting for you')
        self.assertContains(
            self.client.get('/dashboard/settings/notifications/'), 'Email a daily summary'
        )
