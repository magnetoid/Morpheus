"""A shopper who leaves PayPal lands where they can pay the order they placed
(v0.239.0), never in the old three-step checkout with an empty cart."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.orders.models import Order
from plugins.installed.payments.models import PaymentTransaction


def _order(number='PP-1'):
    return Order.objects.create(
        order_number=number, email='b@example.test', status='pending',
        payment_status='unpaid', subtotal=Money(10, 'USD'), total=Money(10, 'USD'),
    )  # fmt: skip


class PayPalWayBackTests(TestCase):
    def test_cancelling_leads_to_the_orders_pay_page(self):
        order = _order()
        session = self.client.session
        session['checkout_order_number'] = order.order_number
        session.save()
        response = self.client.get('/payments/paypal/cancel/')
        self.assertRedirects(response, f'/pay/{order.public_token}/', fetch_redirect_response=False)

    def test_cancelling_with_no_order_leads_to_the_cart(self):
        response = self.client.get('/payments/paypal/cancel/')
        self.assertRedirects(response, '/cart/', fetch_redirect_response=False)

    def test_a_return_nobody_knows_leads_to_the_cart(self):
        response = self.client.get('/payments/paypal/return/', {'token': 'unknown'})
        self.assertRedirects(response, '/cart/', fetch_redirect_response=False)
        response = self.client.get('/payments/paypal/return/')
        self.assertRedirects(response, '/cart/', fetch_redirect_response=False)

    def test_a_failed_capture_leads_to_the_orders_pay_page(self):
        from unittest import mock

        order = _order('PP-2')
        PaymentTransaction.objects.create(
            order=order, provider='paypal', provider_transaction_id='PAYPAL-9',
            amount=Money(Decimal('10'), 'USD'), status=PaymentTransaction.Status.PENDING,
        )  # fmt: skip
        with mock.patch(
            'plugins.installed.payments.services.paypal.capture_order',
            return_value={'success': False, 'error': 'declined'},
        ):
            response = self.client.get('/payments/paypal/return/', {'token': 'PAYPAL-9'})
        self.assertRedirects(response, f'/pay/{order.public_token}/', fetch_redirect_response=False)
