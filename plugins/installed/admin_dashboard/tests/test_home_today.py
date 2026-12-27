"""The home page's Today list (v0.245.0, core/today.py).

Every row is its app's own count and an address, and the address must open a list of
exactly what was counted: "3 orders to ship" over a list of nine is worse than no row.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.utils import timezone
from djmoney.money import Money

from core import today
from plugins.registry import app_registry

HOME = '/dashboard/'


def _rows(user=None) -> dict:
    return {r['key']: r for r in today.collect(user)}


class TodayCase(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(
            username='today', email='today@x.test', password='x', is_staff=True
        )
        self.client.force_login(self.staff)

    def product(self, **fields):
        from plugins.installed.catalog.models import Product

        n = Product.objects.count()
        fields = {
            'name': f'Lamp {n}',
            'slug': f'lamp-{n}',
            'sku': f'LAMP-{n}',
            'price': Money(10, 'USD'),
            'status': 'active',
            **fields,
        }
        return Product.objects.create(**fields)

    def order(self, product=None, *, quantity=1, sent=0, **fields):
        from plugins.installed.orders.models import Order, OrderItem

        order = Order.objects.create(
            email='buyer@x.test',
            subtotal=Money(Decimal('10'), 'USD'),
            total=Money(Decimal('10'), 'USD'),
        )
        Order.objects.filter(pk=order.pk).update(**fields)
        OrderItem.objects.create(
            order=order,
            product=product or self.product(),
            product_name='Lamp',
            quantity=quantity,
            fulfilled_quantity=sent,
            unit_price=Money(10, 'USD'),
            total_price=Money(10 * quantity, 'USD'),
        )
        return Order.objects.get(pk=order.pk)

    def listed(self, key) -> set[str]:
        """The order numbers the row's own address lists."""
        body = self.client.get(_rows()[key]['url']).content.decode()
        return set(re.findall(r'class="font-medium hover:underline">#([^<]+)</a>', body))


class OrderRowTests(TodayCase):
    def test_nothing_waits_on_an_empty_store(self):
        self.assertEqual(today.collect(), [])
        self.assertContains(self.client.get(HOME), 'Nothing waits for you right now')

    def test_orders_to_ship(self):
        wanted = {
            self.order(payment_status='paid', status='confirmed').order_number,
            self.order(payment_status='authorized', status='confirmed').order_number,
            self.order(payment_gateway='cod', status='confirmed').order_number,
            self.order(
                payment_status='paid', status='partially_fulfilled', quantity=2, sent=1
            ).order_number,
        }
        # Left at checkout, waiting for a transfer, sent, done, closed, nothing to send.
        self.order(payment_gateway='stripe', status='pending')
        self.order(payment_gateway='manual', status='confirmed')
        self.order(payment_status='paid', status='confirmed', sent=1)
        self.order(payment_status='paid', status='fulfilled')
        self.order(payment_status='paid', status='shipped')
        self.order(payment_status='paid', status='cancelled')
        self.order(self.product(requires_shipping=False), payment_status='paid', status='confirmed')
        # A download left switched to "ships" is delivered by its own app.
        self.order(self.product(product_type='digital'), payment_status='paid', status='confirmed')
        self.assertEqual(_rows()['orders.to_ship']['count'], 4)
        self.assertEqual(self.listed('orders.to_ship'), wanted)
        self.assertContains(self.client.get(HOME), 'Orders to ship')

    def test_a_row_leaves_once_its_last_order_does(self):
        order = self.order(payment_status='paid', status='confirmed')
        self.assertIn('orders.to_ship', _rows())
        order.items.update(fulfilled_quantity=1)
        self.assertNotIn('orders.to_ship', _rows())

    def test_an_order_on_account_ships_whatever_way_to_pay_is_tried(self):
        order = self.order(
            payment_gateway='stripe', status='confirmed', metadata={'on_credit': True}
        )
        self.assertEqual(self.listed('orders.to_ship'), {order.order_number})

    def test_goods_paid_back_instead_of_sent_are_not_to_ship(self):
        from plugins.installed.orders.exchange import UNPAID_NOTE
        from plugins.installed.orders.models import Refund
        from plugins.installed.orders.refunds import ReturnRequest

        def half_sent(refund):
            order = self.order(
                payment_status='partially_refunded',
                status='partially_fulfilled',
                quantity=2,
                sent=1,
            )
            Refund.objects.create(order=order, amount=Money(refund, 'USD'), is_processed=True)
            return order

        half_sent(10)  # the unit left behind was paid back
        goodwill = half_sent(3)
        # The unit that was sent came back; the other one is still owed.
        returned = half_sent(10)
        ReturnRequest.objects.create(
            order=returned, state='refunded', refund=returned.refunds.get()
        )
        unpaid_exchange = half_sent(10)
        unpaid_exchange.refunds.update(notes=UNPAID_NOTE.format(rma='RMA-1'))
        self.assertEqual(
            self.listed('orders.to_ship'),
            {o.order_number for o in (goodwill, returned, unpaid_exchange)},
        )

    def test_payments_to_confirm(self):
        wanted = {
            self.order(payment_gateway='manual', status='pending').order_number,
            self.order(payment_gateway='cod', status='shipped').order_number,
        }
        self.order(payment_gateway='cod', status='confirmed')
        self.order(payment_gateway='manual', status='cancelled')
        self.order(payment_gateway='manual', status='shipped', payment_status='paid')
        self.assertEqual(_rows()['orders.payment_to_confirm']['count'], 2)
        self.assertEqual(self.listed('orders.payment_to_confirm'), wanted)

    def test_cancelled_orders_still_paid(self):
        from plugins.installed.orders.models import Refund

        now = timezone.now()
        wanted = self.order(payment_status='paid', status='cancelled', cancelled_at=now)
        part = self.order(payment_status='partially_refunded', status='cancelled', cancelled_at=now)
        Refund.objects.create(order=part, amount=Money(4, 'USD'), is_processed=True)
        given_back = self.order(payment_status='paid', status='cancelled', cancelled_at=now)
        for amount in (4, 6):
            Refund.objects.create(order=given_back, amount=Money(amount, 'USD'), is_processed=True)
        self.order(payment_status='paid', status='cancelled', cancelled_at=now - timedelta(days=60))
        self.assertEqual(_rows()['orders.refund_due']['count'], 2)
        self.assertEqual(self.listed('orders.refund_due'), {wanted.order_number, part.order_number})

    def test_the_most_pressing_row_comes_first(self):
        self.order(payment_status='paid', status='confirmed')
        self.order(payment_status='paid', status='cancelled', cancelled_at=timezone.now())
        self.assertEqual(
            [r['key'] for r in today.collect()], ['orders.refund_due', 'orders.to_ship']
        )

    def test_the_export_is_what_the_list_shows(self):
        ship = self.order(payment_status='paid', status='confirmed')
        other = self.order(payment_gateway='stripe', status='pending')
        csv = self.client.get('/dashboard/orders/export/?todo=to_ship').getvalue().decode()
        self.assertIn(ship.order_number, csv)
        self.assertNotIn(other.order_number, csv)

    def test_an_unknown_todo_lists_everything(self):
        self.order(payment_gateway='stripe', status='pending')
        self.assertContains(self.client.get('/dashboard/orders/?todo=nonsense'), 'buyer@x.test')


class OtherAppRowTests(TodayCase):
    def _count_and_page(self, key):
        row = _rows()[key]
        page = self.client.get(row['url'])
        self.assertEqual(page.status_code, 200, row['url'])
        return row['count'], page.content.decode()

    def test_returns_to_answer(self):
        from plugins.installed.orders.refunds import ReturnRequest

        ReturnRequest.objects.create(order=self.order(status='delivered'), state='requested')
        self.assertEqual(self._count_and_page('returns.requested')[0], 1)

    def test_mail_is_counted_by_conversation(self):
        from plugins.installed.crm.models import MailAccount, MailMessage

        account = MailAccount.objects.create(label='Shop', email_address='shop@x.test')

        def mail(subject, thread, **kw):
            return MailMessage.objects.create(
                account=account,
                direction=kw.pop('direction', 'in'),
                subject=subject,
                thread_key=thread,
                from_address='a@x.test',
                message_id=f'<{subject}>',
                **kw,
            )

        mail('First-of-two', 't1')
        mail('Second-of-two', 't1')
        mail('Without-thread', '')
        mail('Already-read', 't2', is_read=True)
        mail('Sent-by-us', 't3', direction='out')
        mail('Gone-from-server', 't4', removed_at=timezone.now())
        count, body = self._count_and_page('crm.mail')
        self.assertEqual(count, 2)
        self.assertEqual(body.count('-of-two</a>'), 1)  # one row for the conversation
        self.assertIn('Without-thread', body)
        self.assertNotIn('Already-read', body)

    def test_chats_and_follow_ups(self):
        from plugins.installed.crm.models import ChatThread, CrmTask

        ChatThread.objects.create(email='waiting-guest@x.test', unread_staff=2)
        ChatThread.objects.create(email='answered-guest@x.test', unread_staff=0)
        CrmTask.objects.create(title='Due-now', due_at=timezone.now() - timedelta(hours=1))
        CrmTask.objects.create(title='Due-later', due_at=timezone.now() + timedelta(days=3))
        count, body = self._count_and_page('crm.chats')
        self.assertEqual(count, 1)
        self.assertIn('waiting-guest@x.test', body)
        self.assertNotIn('answered-guest@x.test', body)
        count, body = self._count_and_page('crm.tasks')
        self.assertEqual(count, 1)
        self.assertIn('Due-now', body)
        self.assertNotIn('Due-later', body)

    def test_reviews_a_person_must_decide_on(self):
        from plugins.installed.catalog.models import Review

        def review(body, **kw):
            n = get_user_model().objects.count()
            who = get_user_model().objects.create_user(username=f'r{n}', email=f'r{n}@x.test')
            return Review.objects.create(
                product=self.product(), customer=who, rating=5, body=body, **kw
            )

        review('Waiting-review')
        review('Hidden-buyer-review', is_verified_purchase=True)
        review('Shown-review', is_approved=True)
        old = review('Old-review')
        Review.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=90))
        count, body = self._count_and_page('reviews.waiting')
        self.assertEqual(count, 1)
        self.assertIn('Waiting-review', body)
        self.assertNotIn('Hidden-buyer-review', body)
        self.assertNotIn('Old-review', body)

    def test_a_review_the_shop_decided_on_never_comes_back(self):
        from plugins.installed.catalog.models import Review

        spam = Review.objects.create(
            product=self.product(), customer=self.staff, rating=1, body='Spam'
        )
        self.assertContains(self.client.get('/dashboard/reviews/?filter=waiting'), 'Keep hidden')
        self.client.post(f'/dashboard/reviews/{spam.pk}/action/', {'action': 'hide'})
        spam.refresh_from_db()
        self.assertIsNotNone(spam.moderated_at)
        self.assertNotIn('reviews.waiting', _rows())

    def test_low_stock_counts_what_the_stock_page_lists(self):
        from plugins.installed.catalog.variants import ensure_stock_variant
        from plugins.installed.inventory.models import StockLevel, Warehouse

        house = Warehouse.objects.create(name='Main', code='main')
        for name, units in (('Gone-lamp', 0), ('Few-lamp', 2), ('Plenty-lamp', 90)):
            StockLevel.objects.create(
                variant=ensure_stock_variant(self.product(name=name)),
                warehouse=house,
                quantity=units,
            )
        count, body = self._count_and_page('inventory.low_stock')
        self.assertEqual(count, 2)
        self.assertIn('1 at 0', _rows()['inventory.low_stock']['hint'])
        self.assertIn('Few-lamp', body)
        self.assertNotIn('Plenty-lamp', body)

    def test_new_quote_requests(self):
        from plugins.installed.b2b.models import Quote
        from plugins.installed.quote_requests.models import QuoteRequest

        base = {'email': 'q@x.test', 'use': 'home', 'country': 'US'}
        QuoteRequest.objects.create(name='New-person', **base)
        QuoteRequest.objects.create(name='Closed-person', state='closed', **base)
        sent = Quote.objects.create(state='sent')
        QuoteRequest.objects.create(name='Priced-person', quote=sent, **base)
        count, body = self._count_and_page('quote_requests.new')
        self.assertEqual(count, 1)
        self.assertIn('New-person', body)
        self.assertNotIn('Closed-person', body)
        self.assertNotIn('Priced-person', body)

    def test_webhooks_given_up_this_week(self):
        from core.models import WebhookEndpoint
        from plugins.installed.webhooks_ui.models import WebhookDelivery

        endpoint = WebhookEndpoint.objects.create(name='ERP', url='https://erp.example/hook')
        for event, status in (('order.paid', 'dlq'), ('order.placed', 'delivered')):
            WebhookDelivery.objects.create(endpoint=endpoint, event_name=event, status=status)
        old = WebhookDelivery.objects.create(
            endpoint=endpoint, event_name='order.shipped', status='dlq'
        )
        WebhookDelivery.objects.filter(pk=old.pk).update(
            created_at=timezone.now() - timedelta(days=30)
        )
        count, body = self._count_and_page('webhooks.given_up')
        self.assertEqual(count, 1)
        self.assertIn('order.paid', body)
        self.assertNotIn('order.shipped', body)

    def test_a_label_the_carrier_never_confirmed_opens_its_order(self):
        from plugins.installed.shipping.models import ShippingLabel

        order = self.order(payment_status='paid', status='confirmed')
        label = ShippingLabel.objects.create(order=order, provider='shippo', status='unconfirmed')
        _, body = self._count_and_page(f'shipping.label.{label.pk}')
        self.assertIn(order.order_number, body)
        ShippingLabel.objects.create(order=order, provider='shippo', status='bought')
        self.assertNotIn(f'shipping.label.{label.pk}', _rows())


class ListRulesTests(TodayCase):
    def test_a_switched_off_app_leaves_the_list(self):
        from plugins.installed.quote_requests.models import QuoteRequest

        QuoteRequest.objects.create(name='N', email='q@x.test', use='home', country='US')
        self.assertIn('quote_requests.new', _rows())
        app_registry._active.discard('quote_requests')
        self.addCleanup(app_registry._active.add, 'quote_requests')
        self.assertNotIn('quote_requests.new', _rows())

    def test_a_role_sees_only_what_it_may_open(self):
        self.order(payment_status='paid', status='confirmed')
        with patch('core.authz.viewer', return_value=lambda capability: False):
            self.assertEqual(today.collect(self.staff), [])

    def test_an_agents_own_scopes_decide_what_it_reads(self):
        self.order(payment_status='paid', status='confirmed')
        self.assertEqual(today.collect(self.staff, scopes=['system.read']), [])
        self.assertTrue(today.collect(self.staff, scopes=['orders.read']))
        self.assertTrue(today.collect(None, scopes={'*'}))

    def test_a_tile_has_no_link_to_a_report_its_reader_may_not_open(self):
        def can(capability):
            return capability != 'analytics.read'

        home = 'plugins.installed.admin_dashboard.views_split.home.viewer'
        with patch(home, return_value=can):
            body = self.client.get(HOME).content.decode()
        self.assertIn('Total sales', body)
        self.assertNotIn('href="/dashboard/analytics/?preset', body)
        self.assertIn('href="/dashboard/analytics/?preset', self.client.get(HOME).content.decode())

    def test_a_running_store_does_not_get_the_checklist_back(self):
        done = [
            {'key': k, 'label': k, 'hint': '', 'url': '/', 'done': k != 'logo'}
            for k in ('logo', 'product', 'payments', 'order', 'ai', 'email')
        ]
        steps = 'plugins.installed.admin_dashboard.views_split.home._compute_setup_steps'
        with patch(steps, return_value=done):
            self.assertNotContains(self.client.get(HOME), 'Set up your store')
        done[2]['done'] = False
        with patch(steps, return_value=done):
            self.assertContains(self.client.get(HOME), 'Set up your store')

    def test_a_broken_app_does_not_take_the_list_down(self):
        self.order(payment_status='paid', status='confirmed')
        with patch('plugins.installed.reviews.dashboard.waiting', side_effect=RuntimeError):
            self.assertIn('orders.to_ship', _rows())

    def test_linda_reads_the_same_list(self):
        from core.assistant.tools import admin_ops

        self.order(payment_status='paid', status='confirmed')
        out = admin_ops.store_today_tool.invoke({}, context={'user': self.staff}).output
        self.assertEqual(
            out['waiting'],
            [{'count': 1, 'label': 'order to ship', 'url': '/dashboard/orders/?todo=to_ship'}],
        )


class StoreClockTests(TestCase):
    """The tiles, the Sales page and the visits count the same store days."""

    def _range(self, now, **query):
        from plugins.installed.admin_dashboard.views_split._shared import _resolve_date_range

        with patch('django.utils.timezone.now', return_value=now):
            return _resolve_date_range(RequestFactory().get(HOME, query))

    def setUp(self):
        from core.models import StoreSettings

        StoreSettings.objects.create(timezone='Europe/Belgrade')
        # 00:30 on the 28th in Belgrade, still the 27th in UTC.
        self.now = datetime(2026, 12, 27, 23, 30, tzinfo=UTC)

    def test_today_starts_at_the_stores_midnight(self):
        window = self._range(self.now, preset='today')
        self.assertEqual(window.start, datetime(2026, 12, 27, 23, 0, tzinfo=UTC))
        self.assertEqual((window.from_str, window.to_str, window.days), ('2026-12-28',) * 2 + (1,))

    def test_last_seven_days_are_whole_days(self):
        window = self._range(self.now)
        self.assertEqual(window.start.date(), date(2026, 12, 22))
        self.assertEqual((window.days, window.to_str), (7, '2026-12-28'))
        self.assertEqual(window.prev_end, window.start)

    def test_yesterday_and_a_custom_range(self):
        window = self._range(self.now, preset='yesterday')
        self.assertEqual((window.from_str, window.to_str), ('2026-12-27', '2026-12-27'))
        window = self._range(self.now, **{'from': '2026-12-01', 'to': '2026-12-03'})
        self.assertEqual(
            (window.from_str, window.to_str, window.days), ('2026-12-01', '2026-12-03', 3)
        )
        self.assertEqual(window.end, datetime(2026, 12, 3, 23, 0, tzinfo=UTC))
