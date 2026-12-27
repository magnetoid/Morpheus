"""Orders in fewer clicks (v0.247.0): the To ship queue, shipping several at once, one
button from a paid order to its parcel, a refund with what can go back filled in, and the
arrows that walk the list an order was opened from."""

# ruff: noqa: PLC0415
from __future__ import annotations

import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from djmoney.money import Money

from plugins.installed.orders.models import Order
from plugins.installed.orders.tests.test_batch import fresh, make_order


class _Staff(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_user(
                username='boss', email='boss@x.test', password='x', is_staff=True, is_superuser=True
            )
        )

    def placed(self, order, days_ago: int):
        Order.objects.filter(pk=order.pk).update(
            placed_at=timezone.now() - timedelta(days=days_ago)
        )
        return order

    def page(self, url: str) -> str:
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.content.decode()

    def order_page(self, order, query: str = '') -> str:
        return self.page(f'/dashboard/orders/{order.order_number}/{query}')

    def head(self, html: str) -> str:
        start = html.index('<div class="page-head">')
        return html[start : html.index('<div class="grid', start)]


class QueueTests(_Staff):
    def test_the_queue_is_a_tab_with_its_count(self):
        make_order(('MUG', 1))
        make_order(('MUG', 1), payment='unpaid', gateway='stripe')
        html = self.page('/dashboard/orders/')
        tab = re.search(r'<a href="[^"]*\?todo=to_ship"[^>]*>(.*?)</a>', html, re.S)
        self.assertRegex(' '.join(tab[1].split()), r'To ship <span[^>]*>1</span>')
        self.assertNotIn('is-active', tab[0])

    def test_opening_it_leaves_all_and_a_status_replaces_it(self):
        make_order(('MUG', 1))
        html = self.page('/dashboard/orders/?todo=to_ship')
        nav = html[html.index('aria-label="Status tabs"') :]
        nav = nav[: nav.index('</nav>')]
        self.assertEqual(nav.count('is-active'), 1)
        self.assertIn('is-active', re.search(r'<a [^>]*todo=to_ship[^>]*>', nav)[0])
        for href in re.findall(r'href="([^"]*status=[^"]*)"', nav):
            self.assertNotIn('todo=', href)

    def test_whoever_waited_longest_is_first(self):
        new, old = (
            self.placed(make_order(('MUG', 1)), 1),
            self.placed(make_order(('MUG', 1)), 9),
        )
        html = self.page('/dashboard/orders/?todo=to_ship')
        self.assertLess(html.index(f'#{old.order_number}<'), html.index(f'#{new.order_number}<'))
        html = self.page('/dashboard/orders/')
        self.assertLess(html.index(f'#{new.order_number}<'), html.index(f'#{old.order_number}<'))

    def test_only_a_row_that_waits_has_a_ship_button(self):
        ready = make_order(('MUG', 3))
        unpaid = make_order(('MUG', 1), payment='unpaid', gateway='stripe')
        html = self.page('/dashboard/orders/')
        self.assertIn(f'aria-label="Ship order #{ready.order_number}"', html)
        self.assertNotIn(f'aria-label="Ship order #{unpaid.order_number}"', html)
        self.assertIn('3 units', self.page('/dashboard/orders/?todo=to_ship'))

    def test_an_empty_queue_says_so(self):
        self.assertIn('Nothing waits to be shipped', self.page('/dashboard/orders/?todo=to_ship'))

    def test_partly_shipped_orders_have_their_filter(self):
        order = make_order(('MUG', 2), status='partially_fulfilled')
        self.assertIn(
            order.order_number, self.page('/dashboard/orders/?status=partially_fulfilled')
        )
        html = self.page('/dashboard/orders/')
        self.assertIn('?status=partially_fulfilled', html)
        self.assertNotIn('?status=refunded', html, 'a state no order is in is no tab')


class ShipSeveralTests(_Staff):
    URL = '/dashboard/orders/ship/'

    def test_the_page_shows_what_leaves_and_what_does_not(self):
        ready = make_order(
            ('MUG', 2),
            shipping_address={'first_name': 'Ana', 'city': 'Kotor', 'country': 'ME'},
        )
        unpaid = make_order(('MUG', 1), payment='unpaid', gateway='stripe')
        html = self.client.post(self.URL, {'ids': [str(ready.pk), str(unpaid.pk)]}).content.decode()
        self.assertIn(f'name="tracking_{ready.order_number}"', html)
        self.assertIn('2 × Mug', html)
        self.assertIn('Kotor, ME', html)
        self.assertNotIn(f'name="tracking_{unpaid.order_number}"', html)
        self.assertIn('it is not paid yet', html)
        self.assertFalse(ready.fulfillments.exists(), 'looking ships nothing')

    def test_sending_the_page_back_ships_them(self):
        one, two = make_order(('MUG', 1)), make_order(('LAMP', 1))
        html = self.client.post(self.URL, {'ids': [str(one.pk), str(two.pk)]}).content.decode()
        fields: dict = {}
        for name, value in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', html):
            fields.setdefault(name, []).append(value)
        fields.pop('csrfmiddlewaretoken', None)
        response = self.client.post(
            self.URL,
            {**fields, 'carrier': 'DHL', f'tracking_{one.order_number}': 'T-9'},
            follow=True,
        )
        self.assertContains(response, 'Shipped 2 orders.')
        self.assertEqual(response.request['QUERY_STRING'], 'todo=to_ship')
        self.assertEqual(one.fulfillments.get().tracking_number, 'T-9')
        self.assertEqual(two.fulfillments.get().carrier, 'DHL')
        self.assertEqual({fresh(one).status, fresh(two).status}, {'shipped'})

    def test_enter_in_a_field_ships_nothing(self):
        order = make_order(('MUG', 1))
        html = self.client.post(self.URL, {'ids': [str(order.pk)]}).content.decode()
        form = html[html.index('id="ship-form"') :]
        first = re.search(r'<button[^>]*type="submit"[^>]*>', form)[0]
        self.assertIn('disabled', first)

    def test_a_refunded_order_is_left_out_and_its_own_page_warns(self):
        from plugins.installed.orders.models import Refund

        order = make_order(('MUG', 2), payment='partially_refunded')
        Refund.objects.create(order=order, amount=Money(10, 'EUR'), is_processed=True)
        html = self.client.post(self.URL, {'ids': [str(order.pk)]}).content.decode()
        self.assertNotIn(f'name="tracking_{order.order_number}"', html)
        self.assertIn('money was refunded on it', html)
        self.assertIn(
            'Money was refunded', self.page(f'/dashboard/orders/{order.order_number}/fulfill/')
        )

    def test_a_bulk_or_row_action_comes_back_to_its_list(self):
        order = make_order(('MUG', 1), payment='unpaid', gateway='cod')
        html = self.page('/dashboard/orders/?todo=to_ship')
        self.assertGreaterEqual(html.count('/dashboard/orders/bulk/?todo=to_ship'), 2)
        response = self.client.post(
            '/dashboard/orders/bulk/?todo=to_ship', {'action': 'mark_paid', 'ids': [str(order.pk)]}
        )
        self.assertRedirects(response, '/dashboard/orders/?todo=to_ship')

    def test_nonsense_and_a_plain_visit_go_to_the_queue(self):
        self.assertRedirects(self.client.get(self.URL), '/dashboard/orders/?todo=to_ship')
        response = self.client.post(self.URL, {'ids': ['nope']})
        self.assertRedirects(response, '/dashboard/orders/?todo=to_ship')

    def test_the_slips_print_together_a_page_each(self):
        one, two = make_order(('MUG', 1)), make_order(('LAMP', 1))
        response = self.client.post(
            '/dashboard/orders/bulk/',
            {'action': 'packing_slips', 'ids': [str(two.pk), str(one.pk)]},
            follow=True,
        )
        html = response.content.decode()
        self.assertEqual(html.count('class="slip"'), 2)
        self.assertLess(html.index(one.order_number), html.index(two.order_number))


class OrderHeadTests(_Staff):
    def primary(self, order, query='') -> str:
        head = self.head(self.order_page(order, query))
        buttons = re.findall(r'<(?:a|button)[^>]*btn-primary[^>]*>(.*?)</(?:a|button)>', head, re.S)
        self.assertLessEqual(len(buttons), 1)
        return re.sub(r'<[^>]+>', '', buttons[0]).strip() if buttons else ''

    def test_a_paid_order_goes_straight_to_its_parcel(self):
        for status in ('pending', 'confirmed', 'processing', 'partially_fulfilled'):
            self.assertEqual(self.primary(make_order(('MUG', 1), status=status)), 'Ship order')

    def test_the_other_states_name_their_next_step(self):
        self.assertEqual(self.primary(make_order(('MUG', 1), status='shipped')), 'Mark delivered')
        self.assertEqual(self.primary(make_order(('MUG', 1), status='fulfilled')), 'Mark shipped')
        transfer = make_order(('MUG', 1), payment='unpaid', gateway='manual')
        self.assertEqual(self.primary(transfer), 'Mark as paid')
        self.assertEqual(self.head(self.order_page(transfer)).count('Mark as paid'), 1)
        self.assertEqual(self.primary(make_order(('MUG', 1), status='cancelled')), '')

    def test_an_order_nobody_paid_can_still_be_sent_from_more(self):
        order = make_order(('MUG', 1), status='pending', payment='unpaid', gateway='stripe')
        self.assertEqual(self.primary(order), '')
        head = self.head(self.order_page(order))
        for label in ('Confirm order', 'Ship a parcel', 'Mark as paid'):
            self.assertIn(label, head)

    def test_one_post_takes_a_new_order_to_shipped(self):
        order = make_order(('MUG', 1), status='pending')
        line = order.items.get()
        self.client.post(
            f'/dashboard/orders/{order.order_number}/fulfill/',
            {f'qty_{line.pk}': '1', 'status': 'in_transit', 'mark_shipped': 'on'},
        )
        self.assertEqual(fresh(order).status, 'shipped')

    def test_the_rail_shows_where_a_sent_order_is(self):
        from plugins.installed.admin_dashboard.views_split.orders import _status_steps

        def at(status):
            steps = _status_steps(make_order(('MUG', 1), status=status))
            return [s['label'] for s in steps if s['current']], sum(s['done'] for s in steps)

        self.assertEqual(at('shipped'), (['Shipped'], 3))
        self.assertEqual(at('partially_fulfilled'), (['Partly shipped'], 3))
        self.assertEqual(at('delivered'), (['Delivered'], 4))
        self.assertEqual(at('fulfilled'), (['Fulfilled'], 3))

    def test_the_customer_is_one_click_away(self):
        buyer = get_user_model().objects.create_user(
            username='ana', email='ana@x.test', password='x', first_name='Ana', last_name='Ilić'
        )
        order = make_order(('MUG', 1), customer=buyer, email='ana@x.test')
        make_order(('MUG', 1), email='Ana@x.test')
        other = make_order(('MUG', 1), email='dana@x.test')
        html = self.order_page(order)
        self.assertRegex(html, rf'href="/dashboard/customers/{buyer.pk}/"[^>]*>Ana Ilić</a>')
        self.assertIn('?q=ana%40x.test">See all 2 orders', html)
        self.assertNotIn(other.order_number, self.page('/dashboard/orders/?q=ana%40x.test'))
        self.assertIn(other.order_number, self.page('/dashboard/orders/?q=ana%40x'))
        self.assertIn(
            'Ordered as a guest', self.order_page(make_order(('MUG', 1), email='g@x.test'))
        )

    def test_refunds_are_added_up_in_the_orders_currency(self):
        from plugins.installed.orders.models import Refund

        order = make_order(('MUG', 3))
        for amount in (5, 7):
            Refund.objects.create(order=order, amount=Money(amount, 'EUR'), is_processed=True)
        html = self.order_page(order)
        self.assertIn('€12.00', html)
        self.assertNotIn('$12', html)


class ArrowsTests(_Staff):
    def links(self, order, query='') -> tuple:
        html = self.order_page(order, query)
        found = []
        for which in ('previous', 'next'):
            link = re.search(rf'data-order-{which} href="([^"]*)"', html)
            found.append(link[1].replace('&amp;', '&') if link else None)
        return tuple(found)

    def number(self, link) -> str:
        return link.split('/orders/')[1].split('/')[0] if link else ''

    def test_they_follow_the_list_newest_first(self):
        old, mid, new = (self.placed(make_order(('MUG', 1)), d) for d in (9, 5, 1))
        before, after = self.links(mid)
        self.assertEqual(
            (self.number(before), self.number(after)), (new.order_number, old.order_number)
        )
        self.assertIsNone(self.links(new)[0])
        self.assertIsNone(self.links(old)[1])

    def test_inside_the_queue_they_skip_what_does_not_wait(self):
        old, unpaid, new = (
            self.placed(make_order(('MUG', 1)), 9),
            self.placed(make_order(('MUG', 1), payment='unpaid', gateway='stripe'), 5),
            self.placed(make_order(('MUG', 1)), 1),
        )
        query = '?todo=to_ship'
        self.assertEqual(self.links(old, query)[1], f'/dashboard/orders/{new.order_number}/{query}')
        html = self.order_page(old, query)
        self.assertIn('1 of 2 in', html)
        self.assertNotIn(unpaid.order_number, self.head(html))

    def test_an_order_just_shipped_still_has_a_next_one(self):
        first, second = (self.placed(make_order(('MUG', 1)), d) for d in (9, 1))
        line = first.items.get()
        response = self.client.post(
            f'/dashboard/orders/{first.order_number}/fulfill/?todo=to_ship',
            {f'qty_{line.pk}': '1', 'status': 'in_transit', 'mark_shipped': 'on'},
        )
        self.assertEqual(
            response['Location'], f'/dashboard/orders/{first.order_number}/?todo=to_ship'
        )
        self.assertEqual(self.number(self.links(first, '?todo=to_ship')[1]), second.order_number)

    def test_equal_values_never_loop_or_skip(self):
        orders = [make_order(('MUG', 1)) for _ in range(4)]
        Order.objects.update(placed_at=timezone.now())
        for query in (
            '?sort=total&dir=asc',
            '?sort=total&dir=desc',
            '?sort=status&dir=desc',
            '?q=x.test',
        ):
            listed = re.findall(
                r'name="ids" value="([^"]+)" form=', self.page(f'/dashboard/orders/{query}')
            )
            by_pk = {str(o.pk): o for o in orders}
            walk = [by_pk[pk].order_number for pk in listed]
            seen, at = [walk[0]], by_pk[listed[0]]
            while nxt := self.number(self.links(at, query)[1]):
                seen.append(nxt)
                at = Order.objects.get(order_number=nxt)
                self.assertLessEqual(len(seen), 4)
            self.assertEqual(seen, walk, query)


class RefundFormTests(_Staff):
    def form(self, order) -> str:
        return self.page(f'/dashboard/orders/{order.order_number}/refund/')

    def amount(self, order) -> str:
        return re.search(r'name="amount"[^>]*value="([^"]*)"', self.form(order))[1]

    def test_what_can_still_go_back_is_filled_in(self):
        from plugins.installed.orders.models import Refund

        order = make_order(('MUG', 3))
        self.assertEqual(self.amount(order), '30.00')
        Refund.objects.create(order=order, amount=Money(12, 'EUR'), is_processed=True)
        self.assertEqual(self.amount(order), '18.00')
        self.assertIn('Amount (EUR)', self.form(order))

    def test_an_unpaid_order_fills_in_nothing(self):
        order = make_order(('MUG', 1), payment='unpaid', gateway='cod')
        self.assertEqual(self.amount(order), '')
        self.assertIn('not marked paid', self.form(order))

    def test_nothing_to_give_back_says_why_and_has_no_form(self):
        from plugins.installed.orders.models import Refund

        done = make_order(('MUG', 1), payment='refunded')
        Refund.objects.create(order=done, amount=Money(10, 'EUR'), is_processed=True)
        held = make_order(('MUG', 1), payment='authorized')
        for order, words in ((done, 'already refunded'), (held, 'held, not charged')):
            html = self.form(order)
            self.assertIn(words, html)
            self.assertNotIn('name="amount"', html)

    def test_a_part_is_still_refused_over_the_rest(self):
        from plugins.installed.orders.models import Refund

        order = make_order(('MUG', 3))
        Refund.objects.create(order=order, amount=Money(12, 'EUR'), is_processed=True)
        html = self.client.post(
            f'/dashboard/orders/{order.order_number}/refund/',
            {'amount': '19', 'reason': 'other', 'settle': ''},
        ).content.decode()
        self.assertIn('exceed', html)
        self.assertEqual(order.refunds.count(), 1)
