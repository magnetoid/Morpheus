"""A vendor is owed money once the order is paid, and stops being owed it when it is paid back."""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from djmoney.money import Money

from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.catalog.models import Product, Vendor
from plugins.installed.marketplace import balances, services
from plugins.installed.marketplace.models import (
    VendorLedgerEntry,
    VendorOrder,
    VendorPayout,
    VendorPayoutAccount,
)
from plugins.installed.orders.models import Order, OrderItem, Refund
from plugins.installed.orders.refunds import RefundService, ReturnRequest


class _Shop(TestCase):
    currency = 'USD'

    def money(self, n):
        return Money(Decimal(str(n)), self.currency)

    def vendor(self, slug, rate=20):
        return Vendor.objects.create(name=slug.title(), slug=slug, commission_rate=rate)

    def order(self, *lines, shipping=0):
        goods = sum(price * qty for _v, price, qty in lines)
        order = Order.objects.create(
            email='b@example.com',
            subtotal=self.money(goods),
            shipping_total=self.money(shipping),
            total=self.money(goods + shipping),
        )
        for i, (vendor, price, qty) in enumerate(lines):
            key = f'{order.pk.hex[:8]}-{i}'
            product = Product.objects.create(
                name=key, slug=key, sku=key, price=self.money(price), vendor=vendor
            )
            OrderItem.objects.create(
                order=order, product=product, product_name=key, quantity=qty,
                unit_price=self.money(price), total_price=self.money(price * qty),
            )  # fmt: skip
        hook_registry.fire(MorpheusEvents.ORDER_PLACED, order=order)
        return order

    def pay(self, order):
        order.payment_status = 'paid'
        order.save()
        hook_registry.fire(MorpheusEvents.ORDER_PAID, order=order)

    def balance(self, vendor):
        acct = VendorPayoutAccount.objects.filter(vendor=vendor).first()
        if acct is None:
            return Decimal('0')
        ledger = sum((e.amount.amount for e in acct.entries.all()), Decimal('0'))
        self.assertEqual(acct.accrued_balance.amount, ledger)
        return acct.accrued_balance.amount

    def staff(self):
        user = get_user_model().objects.create_superuser(
            username='s', email='s@example.test', password='x'
        )
        self.client.force_login(user)


class CreditTests(_Shop):
    def setUp(self):
        self.a, self.b = self.vendor('alpha'), self.vendor('beta')

    def test_placing_owes_nothing_and_paying_owes_once(self):
        order = self.order((self.a, 50, 2))
        self.assertEqual(VendorOrder.objects.get().net.amount, Decimal('80'))
        self.assertEqual(self.balance(self.a), 0)
        self.pay(order)
        self.pay(order)
        self.assertEqual(self.balance(self.a), Decimal('80'))

    def test_cancelling_takes_it_back_once(self):
        order = self.order((self.a, 50, 2))
        self.pay(order)
        order.cancel()
        order.save()
        hook_registry.fire(MorpheusEvents.ORDER_CANCELLED, order=order)
        self.assertEqual(self.balance(self.a), 0)

    def test_cancelling_an_unpaid_order_changes_nothing(self):
        order = self.order((self.a, 50, 2))
        order.cancel()
        order.save()
        self.assertEqual(self.balance(self.a), 0)
        self.assertFalse(VendorLedgerEntry.objects.exists())

    def test_a_partial_refund_takes_its_share_once(self):
        order = self.order((self.a, 50, 1), (self.b, 50, 1))
        self.pay(order)
        refund = RefundService.process(order=order, amount=self.money(50), settle='external')
        hook_registry.fire(MorpheusEvents.PAYMENT_REFUNDED, order=order, refund=refund)
        self.assertEqual(self.balance(self.a), Decimal('20'))
        self.assertEqual(self.balance(self.b), Decimal('20'))

    def test_a_full_refund_in_parts_ends_at_zero(self):
        order = self.order((self.a, 100, 1))
        self.pay(order)
        for i, part in enumerate((33.33, 33.34, 33.33)):
            RefundService.process(
                order=order, amount=self.money(part), notes=f'part {i}', settle='external'
            )
        self.assertEqual(self.balance(self.a), 0)

    def _return(self, order, vendor, **kw):
        item = order.items.get(product__vendor=vendor)
        return ReturnRequest.objects.create(
            order=order,
            items=[{'order_item_id': str(item.pk), 'quantity': 1}],
            state='refunded',
            **kw,
        )

    def test_a_return_costs_only_the_vendor_whose_goods_came_back(self):
        order = self.order((self.a, 50, 1), (self.b, 50, 1), shipping=10)
        self.pay(order)
        refund = RefundService.process(order=order, amount=self.money(50), settle='external')
        rr = self._return(order, self.b, refund=refund)
        hook_registry.fire('return.refunded', return_request=rr, refund=refund)
        self.assertEqual(self.balance(self.a), Decimal('40'))
        self.assertEqual(self.balance(self.b), 0)

    def test_a_product_given_to_another_vendor_is_owed_to_the_one_who_sold_it(self):
        order = self.order((self.a, 100, 1))
        Product.objects.filter(vendor=self.a).update(vendor=self.b)
        self.pay(order)
        self.assertEqual(self.balance(self.a), Decimal('80'))
        self.assertEqual(self.balance(self.b), 0)

    def test_a_returned_product_since_deleted_still_costs_its_vendor(self):
        order = self.order((self.a, 50, 1), (self.b, 50, 1))
        self.pay(order)
        refund = RefundService.process(order=order, amount=self.money(50), settle='external')
        rr = self._return(order, self.b, refund=refund)
        Product.objects.filter(vendor=self.b).delete()
        Product.objects.filter(vendor=self.a).update(vendor=self.b)
        hook_registry.fire('return.refunded', return_request=rr, refund=refund)
        self.assertEqual(self.balance(self.a), Decimal('40'))
        self.assertEqual(self.balance(self.b), 0)

    def test_a_return_paid_in_store_credit_counts(self):
        from plugins.installed.orders import store_credit

        customer = get_user_model().objects.create_user(
            username='c', email='c@example.test', password='x'
        )
        order = self.order((self.a, 100, 1))
        self.pay(order)
        rr = self._return(order, self.a)
        store_credit.issue(customer, amount=self.money(50), reference=str(rr.pk))
        hook_registry.fire('return.refunded', return_request=rr)
        self.assertEqual(self.balance(self.a), Decimal('40'))

    def test_an_unprocessed_refund_takes_nothing(self):
        order = self.order((self.a, 100, 1))
        self.pay(order)
        Refund.objects.create(order=order, amount=self.money(100))
        balances.sync_order(order)
        self.assertEqual(self.balance(self.a), Decimal('80'))

    def test_a_slice_the_vendor_cancelled_is_not_owed(self):
        order = self.order((self.a, 100, 1))
        VendorOrder.objects.update(status='cancelled')
        self.pay(order)
        self.assertEqual(self.balance(self.a), 0)

    def test_an_exchange_order_owes_nothing(self):
        order = self.order((self.a, 100, 1))
        VendorOrder.objects.all().delete()
        order.source = 'exchange'
        self.pay(order)
        self.assertEqual(self.balance(self.a), 0)

    def test_a_payout_already_made_leaves_a_negative_balance(self):
        order = self.order((self.a, 100, 1))
        self.pay(order)
        payout = services.request_vendor_payout(vendor=self.a, amount=self.money(80))
        services.mark_vendor_payout_paid(payout)
        RefundService.process(order=order, amount=self.money(100), settle='external')
        self.assertEqual(self.balance(self.a), Decimal('-80'))


class EuroStoreTests(_Shop):
    currency = 'EUR'

    def test_an_account_with_no_money_takes_the_orders_currency(self):
        vendor = self.vendor('alpha')
        VendorPayoutAccount.objects.create(vendor=vendor, method='unset')  # USD, the column default
        self.pay(self.order((vendor, 100, 1)))
        acct = VendorPayoutAccount.objects.get()
        self.assertEqual(str(acct.accrued_balance), str(self.money(80)))
        payout = services.request_vendor_payout(vendor=vendor, amount=acct.accrued_balance)
        services.mark_vendor_payout_paid(payout)
        self.assertEqual(VendorPayoutAccount.objects.get().lifetime_paid, self.money(80))
        self.assertEqual(self.balance(vendor), 0)

    def test_another_currency_is_never_added_in(self):
        vendor = self.vendor('alpha')
        self.pay(self.order((vendor, 100, 1)))
        self.currency = 'USD'
        with self.assertLogs('morpheus.marketplace', 'ERROR'):
            self.pay(self.order((vendor, 100, 1)))
        self.assertEqual(self.balance(vendor), Decimal('80'))


class CommissionTests(_Shop):
    def test_the_default_commission_applies_to_a_vendor_with_no_rate(self):
        self.order((self.vendor('alpha', rate=0), 100, 1))
        self.assertEqual(VendorOrder.objects.get().commission.amount, Decimal('15'))

    def test_the_rate_set_on_the_vendor_page_wins(self):
        vendor = self.vendor('alpha', rate=20)
        self.staff()
        self.client.post(
            f'/dashboard/marketplace/vendors/{vendor.pk}/',
            {'action': 'set_commission', 'commission_percent': '0'},
        )
        self.order((vendor, 100, 1))
        self.assertEqual(VendorOrder.objects.get().net.amount, Decimal('100'))


class PayoutPageTests(_Shop):
    url = '/dashboard/apps/marketplace/payouts/'

    def setUp(self):
        self.staff()
        self.a = self.vendor('alpha')
        self.pay(self.order((self.a, 100, 1)))
        self.payout = services.request_vendor_payout(vendor=self.a, amount=self.money(80))

    def act(self, action):
        self.client.post(self.url, {'payout_id': str(self.payout.pk), 'action': action})
        self.payout.refresh_from_db()
        return self.payout.status

    def test_mark_paid_takes_it_off_the_balance_once(self):
        self.assertEqual(self.act('mark_paid'), 'paid')
        self.act('mark_paid')
        self.assertEqual(self.balance(self.a), 0)

    def test_a_stale_copy_is_not_paid_twice(self):
        stale = VendorPayout.objects.get(pk=self.payout.pk)
        self.act('mark_paid')
        with self.assertRaises(ValueError):
            services.mark_vendor_payout_paid(stale)
        self.assertEqual(self.balance(self.a), 0)

    def test_a_paid_payout_stays_paid(self):
        self.act('mark_paid')
        self.assertEqual(self.act('mark_processing'), 'paid')
        self.assertEqual(self.act('mark_failed'), 'paid')

    def test_a_malformed_id_is_refused(self):
        response = self.client.post(self.url, {'payout_id': 'x', 'action': 'mark_paid'})
        self.assertEqual(response.status_code, 302)


class RecheckTests(_Shop):
    def test_old_balances_are_put_right(self):
        """Before v0.210.0 placing an order credited it, and "Mark paid" took nothing off."""
        self.staff()
        vendor = self.vendor('alpha')
        paid = self.order((vendor, 100, 1))
        unpaid = self.order((vendor, 50, 1))
        paid.payment_status = 'paid'
        paid.save()
        acct = VendorPayoutAccount.objects.create(
            vendor=vendor, method='x', accrued_balance=self.money(120)
        )
        VendorPayout.objects.create(vendor=vendor, amount=self.money(30), status='paid')
        from importlib import import_module

        from django.apps import apps

        migration = import_module('plugins.installed.marketplace.migrations.0005_seed_ledger')
        migration.seed(apps, None)
        migration.seed(apps, None)
        self.assertEqual(self.balance(vendor), Decimal('120'))  # the deploy changes no balance

        self.client.post('/dashboard/apps/marketplace/payout-accounts/', {'action': 'recheck'})
        self.assertEqual(self.balance(vendor), Decimal('50'))  # 80 earned, 30 paid out
        acct.refresh_from_db()
        self.assertEqual(acct.lifetime_paid, self.money(30))
        self.assertEqual(balances.recheck(), [])
        self.pay(unpaid)
        self.assertEqual(self.balance(vendor), Decimal('90'))

    def test_lindas_tools(self):
        from plugins.installed.marketplace.agent_tools import (
            vendors_balances_tool,
            vendors_recheck_balances_tool,
        )

        vendor = self.vendor('alpha')
        order = self.order((vendor, 100, 1))
        order.payment_status = 'paid'
        order.save()
        self.assertTrue(vendors_recheck_balances_tool.requires_approval)
        out = vendors_recheck_balances_tool.handler().output
        self.assertEqual(out['changed'][0]['vendor'], 'Alpha')
        rows = vendors_balances_tool.handler().output['balances']
        self.assertEqual(rows[0]['balance'], '80.00')

    def test_the_vendor_page_shows_the_history(self):
        self.staff()
        vendor = self.vendor('alpha')
        order = self.order((vendor, 100, 1))
        self.pay(order)
        response = self.client.get(f'/dashboard/marketplace/vendors/{vendor.pk}/')
        self.assertContains(response, 'Balance history')
        self.assertContains(response, f'Order {order.order_number} paid')
