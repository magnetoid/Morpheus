"""An export and an erasure cover every app that keeps something about a person (v0.241.0)."""

from __future__ import annotations

import importlib
import re
from datetime import date
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth import get_user_model
from django.test import TestCase

from core.auth import verified
from core.privacy import names_address, theirs
from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.customers.services import anonymise_customer, gather_customer_data
from plugins.installed.gdpr.models import DataRequest
from plugins.registry import app_registry

# A column whose name says it holds something about a person.
_PERSONAL = re.compile(
    r'email|phone|(^|_)ip(_|$)|(^|_)address($|_line)|first_name|last_name|customer_name'
    r'|user_agent|submitter'
)

# Models that match but are nobody's personal file, each with the reason.
EXEMPT = {
    # Staff, the store and its suppliers: their work or business details.
    'admin.LogEntry': 'what staff did',
    'agent_core.BackgroundAgent': 'staff automations',
    'assistant.AssistantConversation': 'staff chats with Linda',
    'assistant.CodeProposal': 'staff reports',
    'assistant.OpsProposal': 'staff approvals',
    'booking_marketplace.Property': 'a hotel',
    'catalog.Vendor': 'a company that sells here',
    'cms.EmailTemplate': 'staff edits',
    'cms.Form': 'where the store is told',
    'cms.Page': 'staff author',
    'core.AgentApprovalRequest': 'emptied with its run by agent_core',
    'core.AgentRun': 'exported and emptied by agent_core',
    'core.StoreSettings': 'the store',
    'crm.Account': 'a company',
    'crm.MailAccount': "the store's mailbox",
    'dynamic_products.MerchandisingProposal': 'staff review',
    'feedback.FeedbackTicket': 'staff reports',
    'gift_cards.GiftCardLedger': 'staff actor',
    'inventory.StockMovement': 'staff actor',
    'inventory.Warehouse': 'a building',
    'marketing.EmailCampaign': 'a count of recipients',
    'media.MediaAsset': 'staff uploads',
    'morph_errors.ErrorCaptureMode': 'staff switch',
    'morph_errors.ErrorGroup': 'staff decision',
    'morph_self_improvement.SiSuppression': 'staff decision',
    'notifications_center.Notification': 'staff bell',
    'notifications_center.NotificationPreference': 'staff bell',
    'rbac.RoleBinding': 'staff roles',
    'staff_mfa.StaffMfaDevice': 'staff second factor',
    # Kept for a short time or by law.
    'gdpr.DataRequest': 'the proof the request was honoured',
    'morph_errors.ErrorEvent': 'pruned; scrubbed of personal data on the way in',
    'affiliates.AffiliateClick': 'a visitor nobody can name (hashed)',
    'marketing.CouponUsage': 'part of the order',
    'orders.StoreCredit': 'accounts',
    'orders.StoreCreditTxn': 'accounts',
    'customers.CustomerSegment': 'worked out from orders',
    'customers.SegmentMigration': 'worked out from orders',
    # customers.services does these itself.
    'account.EmailAddress': 'customers.services',
    'authtoken.Token': 'customers.services',
    'core_auth.EmailOTP': 'customers.services',
    'customers.Address': 'customers.services',
    'customers.Customer': 'customers.services',
    'morph_audit.AuditEvent': 'customers.services',
    'socialaccount.SocialAccount': 'customers.services',
}


def person(email='ann@shop.test', *, confirmed=True):
    user = get_user_model().objects.create_user(username=email, email=email, password='pw-test')
    if confirmed:
        verified.record(user, email)
    return user


class CoverageTests(TestCase):
    def test_every_model_about_a_person_is_covered_or_says_why_not(self):
        customer = get_user_model()
        missing = []
        for model in apps.get_models():
            label = model._meta.label
            about = any(
                (f.is_relation and f.related_model is customer)
                or (not f.is_relation and _PERSONAL.search(f.name))
                for f in model._meta.local_fields
            )
            if (
                not about
                or label in EXEMPT
                or not model.__module__.startswith(('plugins.', 'core'))
            ):
                continue
            app = model.__module__.removeprefix('plugins.installed.').partition('.')[0]
            try:
                covers = importlib.import_module(f'plugins.installed.{app}.gdpr').COVERS
            except ModuleNotFoundError:
                covers = set()
            if model.__name__ not in covers:
                missing.append(label)
        self.assertEqual(missing, [], "add it to its app's gdpr.py, or a reason to EXEMPT")

    def test_what_an_app_says_it_covers_exists_and_is_wired(self):
        wired = {
            h.__module__
            for h, *_ in (
                hook_registry._unpack(e)[1:]
                for e in hook_registry._handlers[MorpheusEvents.CUSTOMER_DATA_EXPORT]
            )
        }
        for app in app_registry.all_plugins():
            try:
                module = importlib.import_module(f'plugins.installed.{app.name}.gdpr')
            except ModuleNotFoundError:
                continue
            with self.subTest(app=app.name):
                models = importlib.import_module(f'plugins.installed.{app.name}.models')
                for name in module.COVERS:
                    self.assertTrue(hasattr(models, name), name)
                if hasattr(module, 'on_customer_export'):
                    self.assertIn(module.__name__, wired)


class WhoseTests(TestCase):
    def setUp(self):
        from plugins.installed.newsletter.models import NewsletterSubscriber

        self.subscribers = NewsletterSubscriber.objects
        self.subscribers.create(email='ann@shop.test')

    def _mine(self, user):
        return theirs(self.subscribers.all(), user, email='email').count()

    def test_an_address_counts_only_once_it_is_confirmed(self):
        user = person(confirmed=False)
        self.assertEqual(self._mine(user), 0)
        verified.record(user, user.email)
        self.assertEqual(self._mine(user), 1)

    def test_a_row_linked_to_someone_else_is_not_theirs(self):
        self.subscribers.update(customer=person('other@shop.test'))
        self.assertEqual(self._mine(person()), 0)

    def test_an_address_inside_a_longer_one_is_not_a_match(self):
        self.assertTrue(names_address('Bob <b@x.test>, Ann <Ann@shop.test>', 'ann@shop.test'))
        self.assertFalse(names_address('joann@shop.test', 'ann@shop.test'))


class RowsTests(TestCase):
    """One person's trail through the apps, exported and then erased."""

    def setUp(self):
        from djmoney.money import Money

        from plugins.installed.agent_core.models import AgentConversation, AgentMessage
        from plugins.installed.b2b.models import Quote
        from plugins.installed.catalog.models import Product
        from plugins.installed.cms.models import Form, FormSubmission
        from plugins.installed.crm.models import (
            ChatMessage,
            ChatThread,
            CustomerNote,
            Lead,
            MailAccount,
            MailMessage,
        )
        from plugins.installed.draft_orders.models import DraftOrder
        from plugins.installed.inventory.models import BackInStockSubscription
        from plugins.installed.newsletter.models import NewsletterSubscriber
        from plugins.installed.quote_requests.models import QuoteRequest

        self.user = u = person()
        mail = u.email
        product = Product.objects.create(name='Lamp', slug='lamp-gdpr', price=Money(5, 'USD'))
        NewsletterSubscriber.objects.create(email=mail)
        Lead.objects.create(email=mail, first_name='Annika')
        CustomerNote.objects.create(customer=u, body='Annika likes tea')
        thread = ChatThread.objects.create(email=mail)
        ChatMessage.objects.create(thread=thread, sender='visitor', body='Annika here')
        box = MailAccount.objects.create(
            label='L',
            email_address='shop@shop.test',
            imap_host='h',
            imap_username='u',
            imap_password='p',
            smtp_host='h',
            smtp_username='u',
            smtp_password='p',
        )
        self.email = MailMessage.objects.create(
            account=box,
            direction='in',
            message_id='<1@x>',
            from_address=f'Annika <{mail}>',
            to_addresses='shop@shop.test',
            subject='Annika asks',
            body_text='Annika asks',
        )
        self.stranger = MailMessage.objects.create(
            account=box,
            direction='in',
            message_id='<2@x>',
            from_address=f'jo{mail}',
            to_addresses='shop@shop.test',
            subject='Joan asks',
            body_text='Joan asks',
        )
        QuoteRequest.objects.create(
            name='Annika', email=mail, use='home', country='HR', product=product
        )
        Quote.objects.create(contact_email=mail, note_to_customer='Dear Annika')
        DraftOrder.objects.create(customer_email=mail, shipping_address={'first_name': 'Annika'})
        BackInStockSubscription.objects.create(product=product, email=mail)
        form = Form.objects.create(key='contact-gdpr', label='Contact')
        FormSubmission.objects.create(form=form, submitter_email=mail, payload={'n': 'Annika'})
        chat = AgentConversation.objects.create(agent_name='concierge', customer=u)
        AgentMessage.objects.create(conversation=chat, role='user', content='Annika asks')

    def _dump(self) -> str:
        """Every stored value of every row in the database."""
        return '\n'.join(
            f'{m._meta.label} {list(m.objects.values())}'
            for m in apps.get_models()
            if hasattr(m, 'objects') and m._meta.label != 'gdpr.DataRequest'
        )

    def test_the_export_holds_every_apps_part(self):
        out = gather_customer_data(self.user)
        for name in (
            'newsletter.json',
            'contact_history.json',
            'quote_requests.json',
            'quotes.json',
            'draft_orders.json',
            'back_in_stock.json',
            'form_messages.json',
            'assistant_chats.json',
            'bookings.json',
            'sign_ins.json',
            'subscriptions.json',
        ):
            if name == 'bookings.json' and not app_registry.is_active('booking_marketplace'):
                continue
            self.assertIn(name, out)
        history = out['contact_history.json']
        self.assertEqual([e['subject'] for e in history['emails']], ['Annika asks'])
        self.assertEqual(len(history['chats'][0]['messages']), 1)
        self.assertEqual(len(out['newsletter.json']['subscriptions']), 1)
        self.assertEqual(len(out['form_messages.json']), 1)

    def test_no_app_fails_while_exporting(self):
        with self.assertNoLogs('morpheus.hooks', level='ERROR'):
            gather_customer_data(self.user)

    def test_nothing_of_them_is_left(self):
        anonymise_customer(self.user)
        left = [
            line.split(' ')[0]
            for line in self._dump().splitlines()
            if 'Annika' in line or re.search(r'(?<![a-z])ann@shop\.test', line)
        ]
        self.assertEqual(left, [])
        self.stranger.refresh_from_db()
        self.assertEqual(self.stranger.body_text, 'Joan asks')

    def test_an_email_stays_as_an_empty_row_so_the_sync_does_not_fetch_it_again(self):
        anonymise_customer(self.user)
        self.email.refresh_from_db()
        self.assertEqual((self.email.message_id, self.email.body_text), ('<1@x>', ''))


class LinkedByAddressTests(TestCase):
    """The store links some rows to an account by looking its address up. Anyone can sign
    up with someone else's address, so until it is confirmed those links prove nothing."""

    def setUp(self):
        from plugins.installed.b2b.models import Quote
        from plugins.installed.crm.models import Lead, MailAccount, MailMessage
        from plugins.installed.newsletter.models import NewsletterSubscriber

        self.user = u = person(confirmed=False)
        self.lead = Lead.objects.create(
            email=u.email, first_name='Annika', converted_customer=u, status='converted'
        )
        self.box = MailAccount.objects.create(
            label='L',
            email_address='shop@shop.test',
            imap_host='h',
            imap_username='u',
            imap_password='p',
            smtp_host='h',
            smtp_username='u',
            smtp_password='p',
        )
        self.mail = MailMessage.objects.create(
            account=self.box,
            direction='in',
            message_id='<9@x>',
            thread_key=f'{u.email}|annika asks',
            from_address=u.email,
            to_addresses='shop@shop.test',
            subject='Annika asks',
            customer=u,
        )
        Quote.objects.create(contact=u, contact_email=u.email, internal_note='Asked by Annika')
        NewsletterSubscriber.objects.create(email='bea@shop.test', customer=u, status='confirmed')
        NewsletterSubscriber.objects.create(email=u.email, customer=u)

    def test_an_unconfirmed_account_reads_none_of_it(self):
        out = gather_customer_data(self.user)
        self.assertEqual(out['contact_history.json']['leads'], [])
        self.assertEqual(out['contact_history.json']['emails'], [])
        self.assertEqual(out['quotes.json'], [])
        self.assertEqual(out['newsletter.json']['subscriptions'], [])

    def test_an_unconfirmed_account_deletes_none_of_it(self):
        anonymise_customer(self.user)
        self.lead.refresh_from_db()
        self.mail.refresh_from_db()
        self.assertEqual((self.lead.first_name, self.mail.subject), ('Annika', 'Annika asks'))

    def test_once_confirmed_it_is_theirs_but_not_the_address_they_typed_for_another(self):
        from plugins.installed.b2b.models import Quote
        from plugins.installed.newsletter.models import NewsletterSubscriber

        verified.record(self.user, self.user.email)
        out = gather_customer_data(self.user)
        self.assertEqual(len(out['contact_history.json']['leads']), 1)
        self.assertEqual(len(out['contact_history.json']['emails']), 1)
        self.assertEqual(len(out['quotes.json']), 1)
        self.assertEqual(
            [s['email'] for s in out['newsletter.json']['subscriptions']], ['ann@shop.test']
        )
        anonymise_customer(self.user)
        self.mail.refresh_from_db()
        self.assertNotIn('ann', self.mail.thread_key)
        self.assertEqual(Quote.objects.get().internal_note, '')
        self.assertTrue(NewsletterSubscriber.objects.filter(email='bea@shop.test').exists())

    def test_the_stores_own_mailbox_address_owns_none_of_its_mail(self):
        self.mail.customer = None
        self.mail.save()
        owner = person('shop@shop.test')
        self.assertEqual(gather_customer_data(owner)['contact_history.json']['emails'], [])
        anonymise_customer(owner)
        self.mail.refresh_from_db()
        self.assertEqual(self.mail.subject, 'Annika asks')


class OrderTrailTests(TestCase):
    def setUp(self):
        from djmoney.money import Money

        from plugins.installed.catalog.models import Product
        from plugins.installed.orders.models import Order, OrderItem

        self.user = person()
        price = Money(5, 'USD')
        self.product = Product.objects.create(name='Lamp', slug='lamp-trail', price=price)
        self.order = Order.objects.create(
            customer=self.user,
            email=self.user.email,
            status='processing',
            payment_status='paid',
            subtotal=price,
            total=price,
            shipping_address={'first_name': 'Annika', 'last_name': 'Berg'},
        )
        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name='Lamp',
            quantity=1,
            unit_price=price,
            total_price=price,
        )

    def _delete(self):
        self.client.force_login(self.user)
        page = self.client.post('/account/delete/', {'confirm_email': self.user.email})
        self.user.refresh_from_db()
        return page

    def test_a_withdrawal_leaves_no_name_behind(self):
        from plugins.installed.orders.models import WithdrawalNotice
        from plugins.installed.orders.refunds import ReturnRequest

        WithdrawalNotice.objects.create(
            order=self.order, name='A. Berg', email='ann@shop.test', statement='I, A. Berg'
        )
        self.order.log_event('ORDER_WITHDRAWAL', message='A. Berg withdrew from the contract.')
        self.order.log_event('PAYMENT_LINK_SENT', message='Payment link emailed to ann@shop.test.')
        back = ReturnRequest.objects.create(order=self.order, customer_note='I, A. Berg')
        anonymise_customer(self.user)
        self.assertEqual(
            set(self.order.events.values_list('message', flat=True)) - {''},
            {
                '[redacted] withdrew from the contract.',
                'Payment link emailed to [redacted].',
            },
        )
        back.refresh_from_db()
        self.assertEqual(back.customer_note, '')

    def test_an_order_still_to_be_sent_waits(self):
        page = self._delete()
        self.assertContains(page, 'has not been sent yet')
        self.assertTrue(self.user.is_active)

    def test_a_free_replacement_still_to_be_sent_waits_too(self):
        from djmoney.money import Money

        type(self.order).objects.filter(pk=self.order.pk).update(
            source='exchange', total=Money(0, 'USD'), status='confirmed'
        )
        page = self._delete()
        self.assertContains(page, 'has not been sent yet')
        self.assertTrue(self.user.is_active)

    def test_unless_the_store_set_it_not_to_wait(self):
        app = app_registry.get('gdpr')
        with patch.object(app, 'get_config_value', return_value=False):
            self._delete()
        self.assertFalse(self.user.is_active)

    def test_a_sent_order_does_not_hold_the_account(self):
        type(self.order).objects.filter(pk=self.order.pk).update(status='delivered')
        self._delete()
        self.assertFalse(self.user.is_active)


class OtherTrailsTests(TestCase):
    def test_a_staff_account_is_not_deleted_from_the_shop(self):
        user = person()
        user.is_staff = True
        user.save()
        self.client.force_login(user)
        page = self.client.post('/account/delete/', {'confirm_email': user.email})
        self.assertContains(page, 'cannot be deleted here')
        user.refresh_from_db()
        self.assertTrue(user.is_active)

    def test_an_affiliate_with_a_commission_waiting_keeps_an_address_to_be_paid_at(self):
        from plugins.installed.affiliates.models import (
            Affiliate,
            AffiliateConversion,
            AffiliateProgram,
        )
        from plugins.installed.orders.models import Order

        user = person()
        program = AffiliateProgram.objects.create(name='P', slug='p-gdpr')
        aff = Affiliate.objects.create(user=user, program=program, handle='ann')
        order = Order.objects.create(email='x@shop.test', subtotal=5, total=5)
        waiting = AffiliateConversion.objects.create(affiliate=aff, order=order, commission=5)
        anonymise_customer(user)
        aff.refresh_from_db()
        self.assertEqual(aff.payout_email, 'ann@shop.test')
        waiting.delete()
        other = person('bob@shop.test')
        Affiliate.objects.filter(pk=aff.pk).update(user=other)
        anonymise_customer(other)
        aff.refresh_from_db()
        self.assertEqual(aff.payout_email, '')

    def test_a_logged_webhook_keeps_its_event_without_the_address(self):
        from core.models import WebhookEndpoint
        from plugins.installed.webhooks_ui.models import WebhookDelivery

        end = WebhookEndpoint.objects.create(url='https://erp.test/', events=['*'], secret='s')
        row = WebhookDelivery.objects.create(
            endpoint=end,
            event_name='order.placed',
            payload={'order': {'id': '1', 'email': 'ann@shop.test'}, 'cc': 'joann@shop.test'},
        )
        anonymise_customer(person())
        row.refresh_from_db()
        self.assertEqual((row.payload['order']['id'], row.payload['cc']), ('1', 'joann@shop.test'))
        self.assertTrue(row.payload['order']['email'].endswith('@deleted.invalid'))

    def test_the_download_itself_holds_every_part(self):
        import io
        import zipfile

        from plugins.installed.ai_stylist.models import StylistSession, StylistTurn

        user = person()
        session = StylistSession.objects.create(customer=user)
        StylistTurn.objects.create(session=session, role='user', content='hello')
        self.client.force_login(user)
        with self.assertNoLogs('morpheus.hooks', level='ERROR'):
            page = self.client.post('/account/data-export/')
        names = zipfile.ZipFile(io.BytesIO(page.content)).namelist()
        for name in ('contact_history.json', 'drops.json', 'stylist_chats.json', 'quizzes.json'):
            self.assertIn(name, names)


class WholeOrNothingTests(TestCase):
    def test_a_failed_part_leaves_the_account_and_says_so(self):
        user = person()
        self.client.force_login(user)
        with (
            patch(
                'plugins.installed.newsletter.models.NewsletterSubscriber.objects.all',
                side_effect=RuntimeError('down'),
            ),
            self.assertLogs('morpheus.gdpr', level='ERROR'),
        ):
            page = self.client.post('/account/delete/', {'confirm_email': user.email})
        self.assertContains(page, 'nothing was deleted')
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertEqual(DataRequest.objects.get(kind='erasure').status, 'pending')

    def test_a_subscription_is_cancelled_now(self):
        from plugins.installed.subscriptions.models import Plan, Subscription

        user = person()
        plan = Plan.objects.create(name='Gold', slug='gold-gdpr', price=5)
        sub = Subscription.objects.create(customer=user, plan=plan, state='active')
        anonymise_customer(user)
        sub.refresh_from_db()
        self.assertEqual(sub.state, 'cancelled')

    def test_a_provider_that_refuses_stops_the_erasure(self):
        from plugins.installed.subscriptions.models import Plan, Subscription
        from plugins.installed.subscriptions.self_service import Result

        user = person()
        plan = Plan.objects.create(name='Gold', slug='gold-gdpr', price=5)
        Subscription.objects.create(customer=user, plan=plan, state='active')
        self.client.force_login(user)
        refuse = patch(
            'plugins.installed.subscriptions.self_service.cancel',
            return_value=Result(False, 'no answer'),
        )
        with refuse:
            page = self.client.post('/account/delete/', {'confirm_email': user.email})
        self.assertContains(page, 'nothing was deleted')
        user.refresh_from_db()
        self.assertTrue(user.is_active)

    def test_billing_is_ended_after_every_other_app_is_done(self):
        order = [
            (entry[0], entry[1].__module__)
            for entry in hook_registry._handlers[MorpheusEvents.CUSTOMER_ANONYMISE]
        ]
        self.assertEqual(max(order)[1], 'plugins.installed.subscriptions.gdpr')

    def test_a_subscription_that_already_ended_at_stripe_counts_as_ended(self):
        from plugins.installed.subscriptions.billing import stripe_adapter

        with patch.object(stripe_adapter, 'stripe') as stripe:
            stripe.Subscription.delete.side_effect = RuntimeError('No such subscription')
            stripe.Subscription.retrieve.return_value.status = 'canceled'
            stripe_adapter.StripeSubscriptionAdapter._end_now('sub_x')
            stripe.Subscription.retrieve.return_value.status = 'active'
            with self.assertRaises(RuntimeError):
                stripe_adapter.StripeSubscriptionAdapter._end_now('sub_x')

    def test_the_page_says_what_an_unconfirmed_address_leaves_out(self):
        self.client.force_login(person(confirmed=False))
        self.assertContains(self.client.get('/account/delete/'), 'You have not confirmed')
        self.client.force_login(person('bob@shop.test'))
        self.assertNotContains(self.client.get('/account/delete/'), 'You have not confirmed')
        self.assertEqual(self.client.get('/account/data-export/').status_code, 200)


class BookingTests(TestCase):
    def setUp(self):
        if not app_registry.is_active('booking_marketplace'):
            self.skipTest('opt-in app; the CI run with it on covers this')

    def test_an_enquiry_loses_its_person(self):
        from plugins.installed.booking_marketplace.models import StayEnquiry

        StayEnquiry.objects.create(
            name='Annika', email='ann@shop.test', phone='1', message='hello', **self._dates()
        )
        user = person()
        self.assertEqual(len(gather_customer_data(user)['bookings.json']['stay_enquiries']), 1)
        anonymise_customer(user)
        row = StayEnquiry.objects.get()
        self.assertEqual((row.name, row.phone, row.message), ('Deleted user', '', ''))
        self.assertTrue(row.email.endswith('@deleted.invalid'))

    def test_a_booking_to_come_waits(self):
        from datetime import timedelta

        from django.utils import timezone

        from plugins.installed.booking_marketplace.gdpr import on_erasure_blockers
        from plugins.installed.booking_marketplace.models import BookableService, Booking
        from plugins.installed.catalog.models import Vendor

        user, today = person(), timezone.localdate()
        service = BookableService.objects.create(
            name='Kayak',
            slug='kayak-gdpr',
            region='kotor',
            price=5,
            vendor=Vendor.objects.create(name='Coast', slug='coast-gdpr'),
        )
        row = Booking.objects.create(
            service=service,
            customer=user,
            customer_name='Annika',
            customer_email=user.email,
            booking_date=today + timedelta(days=2),
            status='confirmed',
        )
        self.assertEqual(len(on_erasure_blockers([], customer=user)), 1)
        Booking.objects.filter(pk=row.pk).update(booking_date=today - timedelta(days=2))
        self.assertEqual(on_erasure_blockers([], customer=user), [])

    @staticmethod
    def _dates():
        from plugins.installed.booking_marketplace.models import StayEnquiry

        names = {f.name for f in StayEnquiry._meta.fields}
        return {n: date(2027, 1, 2) for n in ('check_in', 'check_out') if n in names}
