"""Refunds that add up (v0.238.4): tax in a return's refund, two equal refunds,
and the order's payment status after money goes back."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from djmoney.money import Money

from plugins.installed.orders.models import Order, OrderItem, Refund
from plugins.installed.orders.refunds import RefundService, ReturnService
from plugins.installed.orders.tests.test_refunds import _setup_order, _succeeded_stripe_tx
from plugins.installed.payments.gateways.stripe_gateway import StripeGateway


def _usd(n):
    return Money(Decimal(str(n)), 'USD')


def _order(*, subtotal, tax='0', shipping='0', discount='0', total):
    return Order.objects.create(
        email='c@example.com',
        subtotal=_usd(subtotal),
        tax_total=_usd(tax),
        shipping_total=_usd(shipping),
        discount_total=_usd(discount),
        total=_usd(total),
    )


def _item(order, price, qty=1):
    return OrderItem.objects.create(
        order=order,
        product_name='Lamp',
        sku='L',
        quantity=qty,
        unit_price=_usd(price),
        total_price=_usd(Decimal(str(price)) * qty),
    )


def _return(order, *lines):
    return ReturnService.create_request(
        order=order, items=[{'order_item_id': str(it.id), 'quantity': q} for it, q in lines]
    )


class ReturnRefundTaxTests(TestCase):
    def test_tax_added_on_top_comes_back_with_the_goods(self):
        order = _order(subtotal='100', tax='20', total='120')
        item = _item(order, '100')
        self.assertEqual(
            ReturnService._compute_refund(_return(order, (item, 1))).amount, Decimal('120.00')
        )

    def test_half_the_goods_bring_half_the_tax(self):
        order = _order(subtotal='100', tax='20', total='120')
        item = _item(order, '50', qty=2)
        self.assertEqual(
            ReturnService._compute_refund(_return(order, (item, 1))).amount, Decimal('60.00')
        )

    def test_the_tax_on_shipping_stays(self):
        # 20% on goods and on shipping: 20 + 2. Shipping is not paid back, so
        # neither is its tax.
        order = _order(subtotal='100', shipping='10', tax='22', total='132')
        item = _item(order, '100')
        self.assertEqual(
            ReturnService._compute_refund(_return(order, (item, 1))).amount, Decimal('120.00')
        )

    def test_a_discount_does_not_bring_back_the_tax_on_shipping(self):
        # Goods 100 less 50, shipping 10, 20% on both: tax 10 + 2. All the goods
        # back is 50 and their 10 of tax; shipping and its 2 stay.
        order = _order(subtotal='100', discount='50', shipping='10', tax='12', total='72')
        item = _item(order, '100')
        self.assertEqual(
            ReturnService._compute_refund(_return(order, (item, 1))).amount, Decimal('60.00')
        )

    def test_tax_inside_the_prices_changes_nothing(self):
        order = _order(subtotal='100', total='100')
        item = _item(order, '100')
        self.assertEqual(
            ReturnService._compute_refund(_return(order, (item, 1))).amount, Decimal('100.00')
        )


class EqualRefundTests(TestCase):
    def _paid(self):
        order, _ = _setup_order(amount='25', qty=2)  # total 50
        order.payment_status = 'paid'
        order.save(update_fields=['payment_status'])
        _succeeded_stripe_tx(order)
        return order

    def test_a_second_equal_refund_later_moves_money_again(self):
        order = self._paid()
        with patch.object(StripeGateway, 'refund', return_value={'success': True}) as gateway:
            first = RefundService.process(order=order, amount=_usd(10))
            Refund.objects.filter(pk=first.pk).update(
                processed_at=timezone.now() - timedelta(minutes=10)
            )
            second = RefundService.process(order=order, amount=_usd(10))
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(gateway.call_count, 2)
        self.assertTrue(Refund.objects.get(pk=second.pk).is_processed)

    def test_a_double_click_is_still_one_refund(self):
        order = self._paid()
        with patch.object(StripeGateway, 'refund', return_value={'success': True}) as gateway:
            first = RefundService.process(order=order, amount=_usd(10))
            second = RefundService.process(order=order, amount=_usd(10))
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(gateway.call_count, 1)
        self.assertTrue(second.repeated)


class PaymentStatusAfterRefundTests(TestCase):
    def _paid(self):
        order, _ = _setup_order(amount='25', qty=2)  # total 50
        order.payment_status = 'paid'
        order.save(update_fields=['payment_status'])
        return order

    def test_part_then_all(self):
        order = self._paid()
        RefundService.process(order=order, amount=_usd(10), settle='external')
        self.assertEqual(Order.objects.get(pk=order.pk).payment_status, 'partially_refunded')
        RefundService.process(order=order, amount=_usd(40), settle='external')
        self.assertEqual(Order.objects.get(pk=order.pk).payment_status, 'refunded')

    def test_a_gateway_refund_counts_too(self):
        order = self._paid()
        _succeeded_stripe_tx(order)
        with patch.object(StripeGateway, 'refund', return_value={'success': True}):
            RefundService.process(order=order, amount=_usd(50))
        self.assertEqual(Order.objects.get(pk=order.pk).payment_status, 'refunded')

    def test_an_order_nobody_paid_keeps_its_status(self):
        order, _ = _setup_order(amount='25', qty=2)
        RefundService.process(order=order, amount=_usd(10), settle='external')
        self.assertEqual(Order.objects.get(pk=order.pk).payment_status, 'unpaid')

    def test_a_partly_refunded_order_still_delivers_its_downloads(self):
        from plugins.installed.digital_products.library import is_delivered

        order = self._paid()
        RefundService.process(order=order, amount=_usd(10), settle='external')
        self.assertTrue(is_delivered(Order.objects.get(pk=order.pk)))

    def test_a_partly_refunded_order_still_counts_as_bought(self):
        from plugins.installed.reviews.views import _bought

        order = self._paid()
        product = order.items.first().product
        RefundService.process(order=order, amount=_usd(10), settle='external')
        self.assertTrue(_bought(order.customer, product))
