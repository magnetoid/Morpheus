"""An edited order holds the stock of its new lines (A10b, v0.201.0).

Reserving, selling and releasing are each done once per order number, so an
order whose lines changed could not add to the holds it made when it was
placed: more units would have gone out unheld, and fewer would have stayed held
for good. ``InventoryService.rebuild_reservation`` gives the order's holds back
and makes them again under the next reference (``<number>#e<n>``), which the
payment and the cancel that come later read too.
"""

from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.db import DatabaseError
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.inventory.models import StockLevel, StockMovement, Warehouse
from plugins.installed.inventory.services import InventoryService, _stock_reference
from plugins.installed.orders.editing import EditError, edit_order
from plugins.installed.orders.models import Order
from plugins.installed.orders.services import CartService, OrderService

_ADDR = {
    'first_name': 'A',
    'last_name': 'B',
    'address_line_1': '1 St',
    'city': 'Town',
    'postal_code': '11000',
    'country': 'US',
}


class EditedOrderStockTests(TestCase):
    def setUp(self):
        warehouse = Warehouse.objects.create(name='Main', code='MAIN', is_default=True)
        self.levels = {}
        for sku, on_hand in (('RB-MUG', 10), ('RB-CAP', 3)):
            product = Product.objects.create(
                name=sku, slug=sku.lower(), sku=f'{sku}-P', status='active', price=10
            )
            variant = ProductVariant.objects.create(
                product=product, name='Std', sku=sku, price=Money(Decimal('10.00'), 'USD')
            )
            self.levels[sku] = StockLevel.objects.create(
                variant=variant, warehouse=warehouse, quantity=on_hand, reserved_quantity=0
            )
        self.order = self._place('rb-a', {'RB-MUG': 2})

    def _place(self, session_key, units):
        cart = CartService.get_or_create_cart(session_key=session_key)
        for sku, quantity in units.items():
            level = self.levels[sku]
            CartService.add_item(
                cart,
                str(level.variant.product_id),
                quantity=quantity,
                variant_id=str(level.variant_id),
            )
        return OrderService.create_from_cart(cart, f'{session_key}@example.com', _ADDR, _ADDR)

    def _held(self, sku):
        level = self.levels[sku]
        level.refresh_from_db()
        return level.reserved_quantity

    def _on_hand(self, sku):
        level = self.levels[sku]
        level.refresh_from_db()
        return level.quantity

    def _line(self, sku):
        return self.order.items.get(sku=sku)

    def test_fewer_units_hold_less_and_more_units_hold_more(self):
        self.assertEqual(self._held('RB-MUG'), 2)

        edit_order(self.order, quantities={self._line('RB-MUG').pk: 1})
        self.assertEqual(self._held('RB-MUG'), 1)

        edit_order(self.order, quantities={self._line('RB-MUG').pk: 4})
        self.assertEqual(self._held('RB-MUG'), 4)
        self.assertEqual(_stock_reference(self.order), f'{self.order.order_number}#e2')

    def test_something_added_is_held_too(self):
        edit_order(self.order, add=[{'sku': 'RB-CAP', 'quantity': 2}])
        self.assertEqual((self._held('RB-MUG'), self._held('RB-CAP')), (2, 2))

    def test_another_orders_hold_is_left_alone(self):
        self._place('rb-b', {'RB-MUG': 3})
        self.assertEqual(self._held('RB-MUG'), 5)

        edit_order(self.order, quantities={self._line('RB-MUG').pk: 1})
        self.assertEqual(self._held('RB-MUG'), 4)

    def test_more_than_the_shelf_holds_is_refused_and_nothing_changes(self):
        with self.assertRaises(EditError) as refused:
            edit_order(self.order, add=[{'sku': 'RB-CAP', 'quantity': 4}])

        self.assertEqual(str(refused.exception), 'There is not enough stock for this change.')
        self.assertEqual((self._held('RB-MUG'), self._held('RB-CAP')), (2, 0))
        self.assertEqual([i.sku for i in self.order.items.all()], ['RB-MUG'])
        self.assertEqual(_stock_reference(self.order), self.order.order_number)
        self.assertFalse(StockMovement.objects.filter(movement_type='unreserve').exists())

    def test_cancelling_an_edited_order_gives_back_what_it_holds_now(self):
        edit_order(self.order, quantities={self._line('RB-MUG').pk: 5})
        self.assertEqual(self._held('RB-MUG'), 5)

        order = Order.objects.get(pk=self.order.pk)
        order.cancel(reason='changed their mind')
        order.save()

        self.assertEqual(self._held('RB-MUG'), 0)
        self.assertEqual(self._on_hand('RB-MUG'), 10)

    def test_paying_an_edited_order_sells_what_it_holds_now(self):
        edit_order(self.order, quantities={self._line('RB-MUG').pk: 3})

        InventoryService.commit_for_order(self.order)

        self.assertEqual((self._held('RB-MUG'), self._on_hand('RB-MUG')), (0, 7))
        # Once, however often the payment is reported.
        InventoryService.commit_for_order(self.order)
        self.assertEqual(self._on_hand('RB-MUG'), 7)

    def test_an_order_that_was_already_sold_is_sold_again_for_its_new_lines(self):
        InventoryService.commit_for_order(self.order)
        self.assertEqual((self._held('RB-MUG'), self._on_hand('RB-MUG')), (0, 8))

        line = self._line('RB-MUG')
        line.quantity = 5
        line.save(update_fields=['quantity'])
        InventoryService.rebuild_reservation(self.order)

        self.assertEqual((self._held('RB-MUG'), self._on_hand('RB-MUG')), (0, 5))

    def test_an_order_with_nothing_counted_is_edited_without_stock_rows(self):
        product = Product.objects.create(
            name='Poster', slug='rb-poster', sku='RB-POSTER', status='active', price=4
        )
        edit_order(self.order, add=[{'sku': 'RB-POSTER', 'quantity': 1}])
        self.assertTrue(self.order.items.filter(product=product).exists())
        self.assertEqual(self._held('RB-MUG'), 2)

    def _poster(self):
        return Product.objects.create(
            name='Poster', slug='rb-poster', sku='RB-POSTER', status='active', price=4
        )

    def test_an_edit_that_leaves_nothing_to_hold_sells_nothing_when_the_order_is_paid(self):
        # Another order holds mugs too: its hold must survive this one's payment.
        self._place('rb-b', {'RB-MUG': 3})
        self._poster()
        edit_order(
            self.order,
            quantities={self._line('RB-MUG').pk: 0},
            add=[{'sku': 'RB-POSTER', 'quantity': 1}],
        )
        self.assertEqual(self._held('RB-MUG'), 3)

        # The order is paid. Its placed lines' hold was given back by the edit,
        # and the new line holds nothing, so there is nothing of it to sell.
        self.assertEqual(InventoryService.commit_for_order(self.order), 0)
        self.assertEqual((self._held('RB-MUG'), self._on_hand('RB-MUG')), (3, 10))
        self.assertFalse(StockMovement.objects.filter(movement_type='sale').exists())

    def test_goods_added_after_such_an_edit_are_held_and_sold_once(self):
        self._poster()
        edit_order(
            self.order,
            quantities={self._line('RB-MUG').pk: 0},
            add=[{'sku': 'RB-POSTER', 'quantity': 1}],
        )
        edit_order(self.order, add=[{'sku': 'RB-CAP', 'quantity': 2}])
        self.assertEqual((self._held('RB-MUG'), self._held('RB-CAP')), (0, 2))
        self.assertEqual(_stock_reference(self.order), f'{self.order.order_number}#e1')

        InventoryService.commit_for_order(self.order)
        self.assertEqual((self._held('RB-CAP'), self._on_hand('RB-CAP')), (0, 1))
        self.assertEqual(self._on_hand('RB-MUG'), 10)

    def test_a_cancelled_order_paid_late_sells_nothing(self):
        order = Order.objects.get(pk=self.order.pk)
        order.cancel(reason='ran out of time')
        order.save()
        self.assertEqual(self._held('RB-MUG'), 0)

        self.assertEqual(InventoryService.commit_for_order(order), 0)
        self.assertEqual((self._held('RB-MUG'), self._on_hand('RB-MUG')), (0, 10))

    def test_a_hold_that_cannot_be_given_back_stops_the_edit(self):
        # The release logs a row it could not write and goes on. An edit must
        # not: the old hold would stay, with the new lines held on top of it.
        write = StockMovement.objects.create

        def failing(**fields):
            if fields.get('movement_type') == 'unreserve':
                raise DatabaseError('could not write')
            return write(**fields)

        patched = mock.patch.object(StockMovement.objects, 'create', side_effect=failing)
        with patched, self.assertRaises(EditError) as refused:
            edit_order(self.order, quantities={self._line('RB-MUG').pk: 5})

        self.assertIn('could not be updated just now', str(refused.exception))
        self.assertEqual(self._held('RB-MUG'), 2)
        self.assertEqual(self._line('RB-MUG').quantity, 2)
        self.assertEqual(_stock_reference(self.order), self.order.order_number)
