"""Ordering now and paying later, within a company's credit limit (R6, v0.223.0)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from djmoney.money import Money

from core.auth import verified
from core.auth.services import issue_otp
from core.hooks import hook_registry
from plugins.installed.b2b import companies, net_terms
from plugins.installed.b2b.tests.test_quotes import switch
from plugins.installed.customers.models import Customer
from plugins.installed.orders.editing import editable_reason
from plugins.installed.orders.models import Order
from plugins.installed.orders.offline import offline_gateways
from plugins.installed.orders.services import mark_paid_by_hand
from plugins.installed.orders.tasks import expire_pending_orders
from plugins.installed.payments.gateway import gateway_registry
from plugins.installed.payments.models import PaymentGatewayConfig
from plugins.installed.payments.services import routing


class TermsCase(TestCase):
    def setUp(self):
        switch(self, net_terms_enabled=True)
        PaymentGatewayConfig.objects.create(
            slug='manual', enabled=True, config={'instructions': 'IBAN 1'}
        )
        self.buyer = self.person('ana@acme.example')
        self.company, _ = companies.save_company('Acme', [self.buyer.email])
        self.terms = net_terms.set_terms(self.company, days=30, limit=Decimal('100'))

    def person(self, email, *, confirmed=True):
        made = Customer.objects.create_user(email=email, username=email, password='x')
        if confirmed:
            verified.record(made, email)
        return made

    def order(self, total, customer=None):
        return Order.objects.create(
            customer=customer or self.buyer,
            email='ana@acme.example',
            subtotal=Money(total, 'USD'),
            total=Money(total, 'USD'),
        )

    def offered(self, user) -> bool:
        return net_terms.SLUG in [m['slug'] for m in routing.picker_gateways(user=user)]

    def take(self, order) -> dict:
        with self.captureOnCommitCallbacks(execute=True):
            return routing.create_payment_intent_for(order, net_terms.SLUG)


class OfferTests(TermsCase):
    def test_a_confirmed_buyer_is_offered_it(self):
        self.assertTrue(self.offered(self.buyer))
        labels = [m['label'] for m in routing.picker_gateways(user=self.buyer)]
        self.assertIn('Pay within 30 days', labels)

    def test_nobody_else_is(self):
        stranger = self.person('eve@else.example')
        squatter = self.person('bob@acme.example', confirmed=False)
        self.company.customers.add(squatter)
        for user in (None, stranger, squatter):
            with self.subTest(user=user):
                self.assertFalse(self.offered(user))

    def test_changing_the_email_takes_it_away(self):
        self.buyer.email = 'other@acme.example'
        self.buyer.save()
        self.assertFalse(self.offered(self.buyer))

    def test_off_inactive_removed_or_used_up(self):
        self.take(self.order(100))
        self.assertFalse(self.offered(self.buyer))
        mark_paid_by_hand(Order.objects.get())
        self.assertTrue(self.offered(self.buyer))
        net_terms.set_terms(self.company, days=30, limit=Decimal('100'), active=False)
        self.assertFalse(self.offered(self.buyer))
        net_terms.set_terms(self.company, days=30, limit=Decimal('100'))
        companies.remove_people(self.company, ['ANA@acme.example'])
        self.assertFalse(self.offered(self.buyer))
        self.company.customers.add(self.buyer)
        switch(self, net_terms_enabled=False)
        self.assertFalse(self.offered(self.buyer))

    def test_it_is_never_the_default(self):
        self.assertEqual(gateway_registry.default(user=self.buyer).slug, 'manual')

    def test_credit_is_spent_only_when_it_was_chosen(self):
        PaymentGatewayConfig.objects.all().delete()
        for slug in ('stripe', 'manual', 'cod'):
            PaymentGatewayConfig.objects.create(slug=slug, enabled=False)
        self.assertEqual(
            [m['slug'] for m in routing.picker_gateways(user=self.buyer)], ['net_terms']
        )
        for slug in ('', 'stripe', 'nonsense'):
            with self.subTest(slug=slug):
                order = self.order(10)
                self.assertFalse(routing.create_payment_intent_for(order, slug)['success'])
                self.assertIsNone(net_terms.due_date(Order.objects.get(pk=order.pk)))
        self.assertTrue(self.take(self.order(10))['success'])


class OnAccountTests(TermsCase):
    def test_the_order_carries_who_owes_it_and_by_when(self):
        order = self.order(80)
        self.assertTrue(self.take(order)['success'])
        order = Order.objects.get()
        due = timezone.localdate() + timedelta(days=30)
        self.assertEqual(order.payment_gateway, 'net_terms')
        self.assertEqual(net_terms.due_date(order), due)
        self.assertEqual(order.payment_status, 'unpaid')
        self.assertEqual(net_terms.owed(self.company, 'USD'), Decimal('80'))
        self.assertIn('company account', mail.outbox[-1].subject)

    def test_over_the_limit_is_refused_and_leaves_no_trace(self):
        self.take(self.order(80))
        second = self.order(21)
        answer = self.take(second)
        self.assertFalse(answer['success'])
        self.assertIn('credit limit', answer['error'])
        second = Order.objects.get(pk=second.pk)
        # A method paid later delivers downloads at once: a refused order must not name one.
        self.assertEqual(second.payment_gateway or '', '')
        self.assertIsNone(net_terms.due_date(second))
        self.assertTrue(self.take(self.order(20))['success'])

    def test_its_lines_stay_as_agreed(self):
        # An edit could raise the total past the limit nobody checks again.
        order = self.order(80)
        self.assertEqual(editable_reason(order), '')
        self.take(order)
        self.assertIn('account', editable_reason(Order.objects.get()))

    def test_no_limit(self):
        net_terms.set_terms(self.company, days=30, limit=None)
        self.assertTrue(self.take(self.order(99999))['success'])

    def test_another_currency_is_never_measured_against_the_limit(self):
        order = self.order(5)
        Order.objects.filter(pk=order.pk).update(total=Money(5, 'EUR'))
        order = Order.objects.get(pk=order.pk)
        self.assertFalse(self.take(order)['success'])

    def test_asking_twice_keeps_the_first_due_date(self):
        order = self.order(80)
        self.take(order)
        md = {**order.metadata, 'net_terms': {**order.metadata['net_terms'], 'due': '2020-01-01'}}
        Order.objects.filter(pk=order.pk).update(metadata=md)
        self.assertTrue(self.take(Order.objects.get(pk=order.pk))['success'])
        self.assertEqual(net_terms.due_date(Order.objects.get()).isoformat(), '2020-01-01')

    def test_trying_a_card_later_still_owes_and_is_never_swept(self):
        order = self.order(80)
        self.take(order)
        Order.objects.update(payment_gateway='stripe', placed_at=timezone.now() - timedelta(days=9))
        self.assertEqual(expire_pending_orders(), 0)
        self.assertEqual(net_terms.owed(self.company, 'USD'), Decimal('80'))

    def test_a_cancelled_order_owes_nothing(self):
        self.take(self.order(80))
        Order.objects.update(status='cancelled')
        self.assertEqual(net_terms.owed(self.company, 'USD'), Decimal('0'))


class OfflineGatewayTests(TermsCase):
    def test_the_app_that_owns_the_method_says_it_is_paid_later(self):
        self.assertEqual(offline_gateways(), ('cod', 'manual', 'net_terms'))
        with mock.patch.object(hook_registry, '_active_check', lambda name: name != 'b2b'):
            self.assertEqual(offline_gateways(), ('cod', 'manual'))


class PayLinkTests(TermsCase):
    def pay(self, order, **data):
        return self.client.post(
            f'/pay/{order.public_token}/', {'payment_method': 'net_terms', **data}
        )

    def test_only_the_signed_in_customer_spends_the_credit(self):
        order = self.order(80)
        page = self.client.get(f'/pay/{order.public_token}/')
        self.assertNotContains(page, 'value="net_terms"')
        self.assertContains(page, "on your company's terms", html=False)
        self.pay(order)
        self.assertNotEqual(Order.objects.get().payment_gateway, 'net_terms')
        self.client.force_login(
            self.person('eve@else.example'), backend='django.contrib.auth.backends.ModelBackend'
        )
        self.pay(order)
        self.assertNotEqual(Order.objects.get().payment_gateway, 'net_terms')

    def test_an_order_on_account_can_be_paid_after_it_arrived(self):
        order = self.order(80)
        self.take(order)
        for status in ('shipped', 'delivered'):
            Order.objects.update(status=status)
            self.assertContains(
                self.client.get(f'/pay/{order.public_token}/'), 'value="manual"', msg_prefix=status
            )
        Order.objects.update(payment_status='paid')
        self.assertNotContains(self.client.get(f'/pay/{order.public_token}/'), 'value="manual"')
        Order.objects.update(payment_status='unpaid', status='cancelled')
        self.assertNotContains(self.client.get(f'/pay/{order.public_token}/'), 'value="manual"')

    def test_another_order_cannot(self):
        order = self.order(80)
        Order.objects.update(status='shipped')
        self.assertNotContains(self.client.get(f'/pay/{order.public_token}/'), 'value="manual"')

    def test_a_buyer_who_confirms_their_email_afterwards_gets_the_terms(self):
        # A quote accepted before that is a guest order: nothing proves whose it is.
        buyer = self.person('leo@acme.example', confirmed=False)
        self.company.customers.add(buyer)
        order = Order.objects.create(
            email=buyer.email, subtotal=Money(80, 'USD'), total=Money(80, 'USD')
        )
        path = f'/pay/{order.public_token}/'
        self.assertContains(self.client.get(path), '/auth/otp/')
        code, _ = issue_otp(buyer.email)
        session = self.client.session
        session['morph_otp_email'] = buyer.email
        session.save()
        self.client.post(reverse('core_auth:otp_verify'), {'code': code})
        self.assertContains(self.client.get(path), 'value="net_terms"')
        self.pay(order)
        self.assertEqual(net_terms.owed(self.company, 'USD'), Decimal('80'))

    def test_no_hint_where_nobody_pays_later(self):
        switch(self, net_terms_enabled=False)
        order = Order.objects.create(
            email='a@b.example', total=Money(8, 'USD'), subtotal=Money(8, 'USD')
        )
        self.assertNotContains(
            self.client.get(f'/pay/{order.public_token}/'), "on your company's terms"
        )

    def test_the_customer_can(self):
        order = self.order(80)
        self.client.force_login(self.buyer, backend='django.contrib.auth.backends.ModelBackend')
        self.assertEqual(self.pay(order).status_code, 302)
        self.assertEqual(Order.objects.get().payment_gateway, 'net_terms')
