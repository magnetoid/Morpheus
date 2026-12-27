"""Shipping several orders in one go (orders/batch.py): the Orders list's Ship page and
Linda's ``orders.ship_many`` share it."""

# ruff: noqa: PLC0415
from __future__ import annotations

from unittest.mock import patch

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.orders import batch


def make_order(*lines, status='confirmed', payment='paid', gateway='', **extra):
    """An order of ``(sku, quantity)`` lines of products that ship."""
    from plugins.installed.catalog.models import Product
    from plugins.installed.orders.models import Order, OrderItem

    total = sum(10 * qty for _sku, qty in lines)
    order = Order.objects.create(
        email=extra.pop('email', 'buyer@x.test'),
        subtotal=Money(total, 'EUR'),
        total=Money(total, 'EUR'),
        status=status,
        payment_status=payment,
        payment_gateway=gateway,
        **extra,
    )
    for sku, qty in lines:
        product, _new = Product.objects.get_or_create(
            sku=sku,
            defaults={'name': sku.title(), 'slug': sku.lower(), 'price': Money(10, 'EUR')},
        )
        OrderItem.objects.create(
            order=order,
            product=product,
            product_name=product.name,
            sku=sku,
            quantity=qty,
            unit_price=Money(10, 'EUR'),
            total_price=Money(10 * qty, 'EUR'),
        )
    return order


def fresh(order):
    from plugins.installed.orders.models import Order

    return Order.objects.get(pk=order.pk)


class ShipOrdersTests(TestCase):
    def test_each_order_leaves_whole_with_its_own_tracking(self):
        one, two = make_order(('MUG', 2), ('LAMP', 1)), make_order(('MUG', 1))
        done = batch.ship_orders(
            [
                {'order_number': one.order_number, 'tracking_number': 'T-1'},
                {'order_number': f'#{two.order_number}', 'tracking_number': 'T-2'},
            ],
            carrier='DHL',
        )
        self.assertEqual(done.shipped, [one.order_number, two.order_number])
        self.assertEqual((done.refused, done.left), ([], []))
        parcel = one.fulfillments.get()
        self.assertEqual((parcel.tracking_number, parcel.carrier), ('T-1', 'DHL'))
        self.assertEqual(sum(i.quantity for i in parcel.items.all()), 3)
        self.assertEqual(fresh(one).status, 'shipped')
        self.assertEqual(fresh(two).tracking_number, 'T-2')

    def test_an_order_that_does_not_wait_is_named_with_the_reason(self):
        unpaid = make_order(('MUG', 1), payment='unpaid', gateway='stripe')
        gone = make_order(('MUG', 1), status='cancelled')
        good = make_order(('MUG', 1))
        done = batch.ship_orders(
            [{'order_number': o.order_number} for o in (unpaid, gone, good)]
            + [{'order_number': 'NOPE'}]
        )
        self.assertEqual(done.shipped, [good.order_number])
        self.assertEqual(
            dict(done.refused),
            {
                unpaid.order_number: 'it is not paid yet',
                gone.order_number: 'it is cancelled',
                'NOPE': 'there is no such order',
            },
        )
        self.assertFalse(unpaid.fulfillments.exists())

    def test_a_second_go_sends_nothing_twice(self):
        order = make_order(('MUG', 1))
        parcels = [{'order_number': order.order_number}] * 2
        self.assertEqual(batch.ship_orders(parcels).shipped, [order.order_number])
        again = batch.ship_orders(parcels)
        self.assertEqual(again.refused, [(order.order_number, 'nothing in it is left to ship')])
        self.assertEqual(order.fulfillments.count(), 1)

    def test_an_order_whose_lines_changed_since_is_left_alone(self):
        order = make_order(('MUG', 2))
        done = batch.ship_orders([{'order_number': order.order_number, 'units': 1}])
        self.assertIn('changed', done.refused[0][1])
        self.assertFalse(order.fulfillments.exists())

    def test_an_edit_that_keeps_the_count_is_noticed_too(self):
        order = make_order(('MUG', 1), metadata={'line_edits': 1})
        done = batch.ship_orders([{'order_number': order.order_number, 'units': 1, 'edits': 0}])
        self.assertIn('changed', done.refused[0][1])

    def test_an_edit_after_the_checks_is_refused_under_the_lock(self):
        from plugins.installed.orders.fulfilment import FulfilmentError, create_fulfillment
        from plugins.installed.orders.models import Order

        order = make_order(('MUG', 1))
        Order.objects.filter(pk=order.pk).update(metadata={'line_edits': 1})
        with self.assertRaises(FulfilmentError):
            create_fulfillment(order)
        self.assertFalse(order.fulfillments.exists())

    def test_an_order_money_was_refunded_on_is_left_for_a_person(self):
        from plugins.installed.orders.models import Refund

        for processed in (True, False):
            order = make_order(('MUG', 1), ('LAMP', 1), payment='partially_refunded')
            Refund.objects.create(order=order, amount=Money(10, 'EUR'), is_processed=processed)
            done = batch.ship_orders([{'order_number': order.order_number}])
            self.assertIn('refunded', done.refused[0][1])
            self.assertFalse(order.fulfillments.exists())

    def test_cash_on_delivery_waits_like_a_paid_order(self):
        order = make_order(('MUG', 1), status='pending', payment='unpaid', gateway='cod')
        self.assertEqual(
            batch.ship_orders([{'order_number': order.order_number}]).shipped,
            [order.order_number],
        )

    def test_what_there_is_no_time_for_still_waits(self):
        order = make_order(('MUG', 1))
        done = batch.ship_orders([{'order_number': order.order_number}], seconds=-1)
        self.assertEqual((done.shipped, done.left), ([], [order.order_number]))
        self.assertFalse(order.fulfillments.exists())

    def test_one_failure_does_not_stop_the_others(self):
        from plugins.installed.orders import fulfilment

        bad, good = make_order(('MUG', 1)), make_order(('MUG', 1))
        real = fulfilment.create_fulfillment

        def create(order, *args, **kwargs):
            if order.pk == bad.pk:
                raise RuntimeError('boom')
            return real(order, *args, **kwargs)

        with patch.object(fulfilment, 'create_fulfillment', create):
            done = batch.ship_orders([{'order_number': o.order_number} for o in (bad, good)])
        self.assertEqual(done.shipped, [good.order_number])
        self.assertNotIn('boom', done.refused[0][1])

    def test_reading_a_page_takes_the_same_queries_however_long_it_is(self):
        for _ in range(2):
            make_order(('MUG', 1), ('LAMP', 2))
        from plugins.installed.orders.models import Order

        few = list(Order.objects.all())
        with self.assertNumQueries(4):
            rows = batch.waiting(few)
        self.assertEqual([(r['units'], r['ready']) for r in rows], [(3, True)] * 2)
        for _ in range(4):
            make_order(('MUG', 1))
        many = list(Order.objects.all())
        with self.assertNumQueries(4):
            batch.waiting(many)


class LindaTests(TestCase):
    def test_she_ships_several_and_says_what_stayed(self):
        from plugins.installed.orders.agent_tools import orders_ship_many_tool as tool

        good, unpaid = (
            make_order(('MUG', 1)),
            make_order(('MUG', 1), payment='unpaid', gateway='stripe'),
        )
        out = tool.invoke(
            {'orders': [{'order_number': o.order_number} for o in (good, unpaid)]}
        ).output
        self.assertEqual(out['shipped'], [good.order_number])
        self.assertEqual(out['not_shipped'][0]['order_number'], unpaid.order_number)
        self.assertTrue(tool.requires_approval)

    def test_she_finds_what_waits_oldest_first(self):
        from plugins.installed.orders.agent_tools import orders_search_tool as tool

        first, second = make_order(('MUG', 1)), make_order(('MUG', 1))
        make_order(('MUG', 1), payment='unpaid', gateway='stripe')
        out = tool.invoke({'waiting': 'to_ship'}).output
        self.assertEqual(
            [o['order_number'] for o in out['orders']], [first.order_number, second.order_number]
        )
        self.assertEqual(out['total'], 2)
