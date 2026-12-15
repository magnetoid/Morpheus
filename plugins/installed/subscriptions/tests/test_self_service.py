"""A customer cancels, pauses and resumes their own subscription (v0.217.0).

One path, ``subscriptions.self_service``, serves the membership page and Linda's
tools. Before it, Linda's tools changed the local row and never told Stripe, so a
"cancelled" member went on being billed; and the renewal emails sent customers to
/membership/ to cancel or pause, where neither existed.

Stripe is mocked at the ``stripe.*`` boundary, as in test_stripe_adapter.
"""

from __future__ import annotations

from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from djmoney.money import Money

from core.hooks import MorpheusEvents, hook_registry
from plugins.installed.subscriptions import self_service
from plugins.installed.subscriptions.membership import entitling_subscriptions
from plugins.installed.subscriptions.models import Plan, Subscription, SubscriptionEvent
from plugins.testing import set_app_settings

_KEY_ACCESSOR = 'plugins.installed.payments.services.stripe.PaymentService.get_stripe_api_key'


def _customer(name):
    return get_user_model().objects.create_user(
        username=name, email=f'{name}@example.test', password='pw'
    )


class _Base(TestCase):
    def setUp(self):
        self.cust = _customer('member')
        self.plan = Plan.objects.create(
            name='Readers', slug='readers', price=Money(5, 'USD'), provider='stripe'
        )
        self.sub = Subscription.objects.create(
            customer=self.cust,
            plan=self.plan,
            state='active',
            provider_subscription_id='sub_123',
            current_period_end=timezone.now() + timedelta(days=10),
        )
        key = mock.patch(_KEY_ACCESSOR, return_value='sk_test_dummy')
        key.start()
        self.addCleanup(key.stop)


class CancelTests(_Base):
    def test_at_period_end_tells_stripe_and_keeps_access(self):
        with mock.patch('stripe.Subscription.modify') as modify:
            result = self_service.cancel(self.sub, by='customer', at_period_end=True)
        self.assertTrue(result.ok, result.reason)
        modify.assert_called_once_with('sub_123', cancel_at_period_end=True)
        self.sub.refresh_from_db()
        self.assertTrue(self.sub.cancel_at_period_end)
        self.assertEqual(self.sub.state, 'active')
        self.assertIn(self.sub, entitling_subscriptions(self.cust))
        self.assertEqual(SubscriptionEvent.objects.get().kind, 'cancelled')

    def test_now_deletes_on_stripe_and_ends_access(self):
        with mock.patch('stripe.Subscription.delete') as delete:
            result = self_service.cancel(self.sub, by='customer', at_period_end=False)
        self.assertTrue(result.ok, result.reason)
        delete.assert_called_once_with('sub_123')
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'cancelled')
        self.assertNotIn(self.sub, entitling_subscriptions(self.cust))

    def test_a_stripe_failure_changes_nothing(self):
        with mock.patch('stripe.Subscription.modify', side_effect=RuntimeError('down')):
            result = self_service.cancel(self.sub, by='customer', at_period_end=True)
        self.assertFalse(result.ok)
        self.assertIn('down', result.reason)
        self.sub.refresh_from_db()
        self.assertFalse(self.sub.cancel_at_period_end)
        self.assertFalse(SubscriptionEvent.objects.exists())

    def test_an_ended_subscription_is_refused(self):
        self.sub.state = 'cancelled'
        self.sub.save()
        with mock.patch('stripe.Subscription.modify') as modify:
            result = self_service.cancel(self.sub, by='customer', at_period_end=True)
        self.assertFalse(result.ok)
        modify.assert_not_called()

    def test_the_event_fires_after_commit(self):
        seen = []
        handlers = list(hook_registry._handlers.get(MorpheusEvents.SUBSCRIPTION_CANCELLED, []))
        self.addCleanup(
            hook_registry._handlers.__setitem__, MorpheusEvents.SUBSCRIPTION_CANCELLED, handlers
        )
        hook_registry.register(MorpheusEvents.SUBSCRIPTION_CANCELLED, lambda **kw: seen.append(kw))
        with (
            mock.patch('stripe.Subscription.modify'),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self_service.cancel(self.sub, by='customer', at_period_end=True)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]['subscription'].pk, self.sub.pk)
        self.assertEqual(seen[0]['by'], 'customer')


class PauseResumeTests(_Base):
    def test_pause_then_resume_reach_stripe(self):
        with mock.patch('stripe.Subscription.modify') as modify:
            self.assertTrue(self_service.pause(self.sub, by='customer').ok)
            self.sub.refresh_from_db()
            self.assertEqual(self.sub.state, 'paused')
            self.assertTrue(self_service.resume(self.sub, by='customer').ok)
        self.assertEqual(
            modify.call_args_list,
            [
                mock.call('sub_123', pause_collection={'behavior': 'void'}),
                mock.call('sub_123', pause_collection=''),
            ],
        )
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'active')
        self.assertEqual(
            list(SubscriptionEvent.objects.order_by('at').values_list('kind', flat=True)),
            ['paused', 'resumed'],
        )

    def test_resume_refuses_what_is_not_paused(self):
        self.assertFalse(self_service.resume(self.sub, by='customer').ok)

    def test_a_manual_subscription_changes_locally(self):
        self.sub.provider_subscription_id = ''
        self.sub.save()
        with mock.patch('stripe.Subscription.modify') as modify:
            self.assertTrue(self_service.pause(self.sub, by='staff').ok)
        modify.assert_not_called()
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'paused')


class LindaToolTests(_Base):
    def test_lindas_cancel_reaches_stripe(self):
        from plugins.installed.subscriptions.agent_tools import subscriptions_cancel_tool

        with mock.patch('stripe.Subscription.modify') as modify:
            out = subscriptions_cancel_tool.invoke({'subscription_id': str(self.sub.id)}).output
        modify.assert_called_once_with('sub_123', cancel_at_period_end=True)
        self.assertTrue(out['cancel_at_period_end'])

    def test_lindas_pause_reports_a_stripe_failure(self):
        from plugins.installed.subscriptions.agent_tools import subscriptions_pause_tool

        with mock.patch('stripe.Subscription.modify', side_effect=RuntimeError('down')):
            out = subscriptions_pause_tool.invoke({'subscription_id': str(self.sub.id)}).output
        self.assertIn('down', out['error'])
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'active')


class MembershipPageTests(_Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.cust)

    def test_switched_off_by_default(self):
        page = self.client.get('/membership/').content.decode()
        self.assertNotIn('data-self-service', page)
        with mock.patch('stripe.Subscription.modify') as modify:
            resp = self.client.post('/membership/cancel/', {'subscription_id': str(self.sub.id)})
        self.assertEqual(resp.status_code, 404)
        modify.assert_not_called()

    def test_the_customer_cancels_at_period_end(self):
        set_app_settings(self, 'subscriptions', customer_can_cancel=True)
        page = self.client.get('/membership/').content.decode()
        self.assertIn('data-self-service="cancel"', page)
        with mock.patch('stripe.Subscription.modify') as modify:
            resp = self.client.post('/membership/cancel/', {'subscription_id': str(self.sub.id)})
        self.assertEqual(resp.status_code, 302)
        modify.assert_called_once_with('sub_123', cancel_at_period_end=True)
        page = self.client.get('/membership/').content.decode()
        self.assertIn('data-membership-ends', page)

    def test_cancel_takes_effect_now_when_set(self):
        set_app_settings(self, 'subscriptions', customer_can_cancel=True, cancel_takes_effect='now')
        with mock.patch('stripe.Subscription.delete') as delete:
            self.client.post('/membership/cancel/', {'subscription_id': str(self.sub.id)})
        delete.assert_called_once_with('sub_123')

    def test_another_customers_subscription_is_not_found(self):
        set_app_settings(self, 'subscriptions', customer_can_cancel=True)
        self.client.force_login(_customer('other'))
        with mock.patch('stripe.Subscription.modify') as modify:
            resp = self.client.post('/membership/cancel/', {'subscription_id': str(self.sub.id)})
        self.assertEqual(resp.status_code, 404)
        modify.assert_not_called()

    def test_pause_and_resume_from_the_page(self):
        set_app_settings(self, 'subscriptions', customer_can_pause=True)
        self.assertIn('data-self-service="pause"', self.client.get('/membership/').content.decode())
        with mock.patch('stripe.Subscription.modify'):
            self.client.post('/membership/pause/', {'subscription_id': str(self.sub.id)})
            self.sub.refresh_from_db()
            self.assertEqual(self.sub.state, 'paused')
            page = self.client.get('/membership/').content.decode()
            self.assertIn('data-self-service="resume"', page)
            self.client.post('/membership/resume/', {'subscription_id': str(self.sub.id)})
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'active')

    def test_a_get_changes_nothing(self):
        set_app_settings(self, 'subscriptions', customer_can_cancel=True)
        resp = self.client.get('/membership/cancel/')
        self.assertEqual(resp.status_code, 405)

    def test_a_guest_is_sent_to_sign_in(self):
        set_app_settings(self, 'subscriptions', customer_can_cancel=True)
        self.client.logout()
        resp = self.client.post('/membership/cancel/', {'subscription_id': str(self.sub.id)})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('login', resp['Location'])


class PauseSurvivesWebhookTests(_Base):
    """Stripe keeps a paused subscription's status 'active' and reports the pause in
    ``pause_collection``; the update webhook used to put the row back to active."""

    def test_the_update_webhook_keeps_a_paused_row_paused(self):
        from plugins.installed.subscriptions.webhooks import _handle_subscription_updated

        with mock.patch('stripe.Subscription.modify'):
            self_service.pause(self.sub, by='customer')
        _handle_subscription_updated(
            {'id': 'sub_123', 'status': 'active', 'pause_collection': {'behavior': 'void'}}
        )
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'paused')
        self.assertNotIn(self.sub, entitling_subscriptions(self.cust))

    def test_a_cleared_pause_reads_active(self):
        from plugins.installed.subscriptions.webhooks import _handle_subscription_updated

        self.sub.state = 'paused'
        self.sub.save()
        _handle_subscription_updated(
            {'id': 'sub_123', 'status': 'active', 'pause_collection': None}
        )
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'active')


class NoProviderCancelTests(_Base):
    """A free or manually billed membership has no provider to end it at period end."""

    def setUp(self):
        super().setUp()
        self.sub.provider_subscription_id = ''
        self.sub.save()

    def test_without_a_period_end_it_ends_now(self):
        self.sub.current_period_end = None
        self.sub.save()
        self.assertTrue(self_service.cancel(self.sub, by='customer', at_period_end=True).ok)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'cancelled')

    def test_with_a_period_end_it_ends_there(self):
        from plugins.installed.subscriptions.models import SubscriptionInvoice
        from plugins.installed.subscriptions.tasks import end_lapsed_cancellations

        SubscriptionInvoice.objects.create(  # offline billing the merchant recorded
            subscription=self.sub,
            period_start=timezone.now() - timedelta(days=20),
            period_end=self.sub.current_period_end,
            amount=Money(5, 'USD'),
            state='paid',
        )

        self.assertTrue(self_service.cancel(self.sub, by='customer', at_period_end=True).ok)
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'active')
        self.assertIn(self.sub, entitling_subscriptions(self.cust))
        end_lapsed_cancellations()
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'active')

        self.sub.current_period_end = timezone.now() - timedelta(minutes=1)
        self.sub.save()
        self.assertNotIn(self.sub, entitling_subscriptions(self.cust))
        end_lapsed_cancellations()
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'cancelled')
        self.assertIsNotNone(self.sub.cancelled_at)

    def test_the_task_leaves_stripe_rows_to_stripe(self):
        from plugins.installed.subscriptions.tasks import end_lapsed_cancellations

        Subscription.objects.filter(pk=self.sub.pk).update(
            provider_subscription_id='sub_123',
            cancel_at_period_end=True,
            current_period_end=timezone.now() - timedelta(minutes=1),
        )
        end_lapsed_cancellations()
        self.sub.refresh_from_db()
        self.assertEqual(self.sub.state, 'active')
