"""A bundle's stock is its components' (v0.232.0): an order for a bundle holds, sells,
releases and restocks each component, and the pages read the components' stock."""

from __future__ import annotations

from types import SimpleNamespace

from django.test import TestCase

from plugins.installed.catalog import bundles
from plugins.installed.catalog.models import Product
from plugins.installed.catalog.variants import ensure_stock_variant
from plugins.installed.inventory.models import StockLevel, Warehouse
from plugins.installed.inventory.services import (
    InsufficientStockError,
    InventoryService,
    product_availability,
)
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


def _product(slug, **kw):
    return Product.objects.create(
        name=slug.title(), slug=slug, sku=slug.upper(), status='active', price=10, **kw
    )


class BundleStockTests(TestCase):
    def setUp(self):
        self.main = Warehouse.objects.create(name='Main', code='MAIN', is_default=True)
        self.kit = _product('kit', product_type='bundle')
        self.lamp = _product('lamp')
        self.bulb = _product('bulb')
        self.lamp_v = ensure_stock_variant(self.lamp)
        self.bulb_v = ensure_stock_variant(self.bulb)
        InventoryService.set_quantity(self.lamp_v, self.main, 5)
        InventoryService.set_quantity(self.bulb_v, self.main, 10)
        bundles.set_components(self.kit, [{'code': 'LAMP'}, {'code': 'BULB', 'quantity': 3}])

    def _level(self, variant):
        return StockLevel.objects.get(variant=variant, warehouse=self.main)

    def _order(self, qty, key='s1'):
        cart = CartService.get_or_create_cart(session_key=key)
        CartService.add_item(cart, str(self.kit.id), quantity=qty)
        return OrderService.create_from_cart(cart, 'buyer@example.com', _ADDR, _ADDR)

    def test_an_order_holds_each_component(self):
        self._order(2)
        self.assertEqual(self._level(self.lamp_v).reserved_quantity, 2)
        self.assertEqual(self._level(self.bulb_v).reserved_quantity, 6)

    def test_a_short_component_refuses_the_order(self):
        cart = CartService.get_or_create_cart(session_key='s1')
        CartService.add_item(cart, str(self.kit.id), quantity=3)  # 9 bulbs
        InventoryService.set_quantity(self.bulb_v, self.main, 8)  # sold elsewhere meanwhile
        with self.assertRaises(InsufficientStockError):
            OrderService.create_from_cart(cart, 'buyer@example.com', _ADDR, _ADDR)
        self.assertFalse(Order.objects.exists())
        self.assertEqual(self._level(self.lamp_v).reserved_quantity, 0)

    def test_payment_sells_and_a_cancel_puts_back(self):
        order = self._order(1)
        InventoryService.commit_for_order(order)
        self.assertEqual(self._level(self.bulb_v).quantity, 7)
        InventoryService.release_reservation(order)
        self.assertEqual(self._level(self.bulb_v).quantity, 10)
        self.assertEqual(self._level(self.lamp_v).quantity, 5)

    def test_a_returned_bundle_restocks_its_components(self):
        order = self._order(2)
        InventoryService.commit_for_order(order)
        line = order.items.get()
        rma = SimpleNamespace(
            rma_number='RMA-1',
            id='x',
            order=order,
            items=[{'order_item_id': str(line.id), 'quantity': 1}],
        )
        InventoryService.restock_for_return(rma)
        self.assertEqual(self._level(self.lamp_v).quantity, 4)  # 5 - 2 + 1
        self.assertEqual(self._level(self.bulb_v).quantity, 7)  # 10 - 6 + 3

    def test_availability_is_the_components(self):
        self.assertEqual(product_availability(self.kit), 'in_stock')
        InventoryService.set_quantity(self.bulb_v, self.main, 2)
        self.assertEqual(product_availability(self.kit), 'out_of_stock')
        self.bulb_v.inventory_policy = 'continue'
        self.bulb_v.save()
        self.assertEqual(product_availability(self.kit), 'backorder')

    def test_an_empty_bundle_is_sold_as_itself(self):
        bundles.set_components(self.kit, [])
        self.assertEqual(product_availability(self.kit), 'in_stock')
        self._order(1)
        self.assertEqual(self._level(self.lamp_v).reserved_quantity, 0)

    def test_the_cart_refuses_more_bundles_than_the_components_cover(self):
        cart = CartService.get_or_create_cart(session_key='c1')
        CartService.add_item(cart, str(self.kit.id), quantity=3)  # 9 of 10 bulbs
        with self.assertRaisesMessage(ValueError, 'Only 3 of this bundle'):
            CartService.add_item(cart, str(self.kit.id), quantity=1)
        self.assertEqual(cart.items.get().quantity, 3)

    def test_a_bundle_with_contents_has_no_stock_card_of_its_own(self):
        from plugins.installed.inventory.stock_card import card

        self.assertIsNone(card(self.kit))
        bundles.set_components(self.kit, [])
        self.assertIsNotNone(card(self.kit))

    def test_a_return_restocks_what_was_sold_even_after_the_bundle_changed(self):
        order = self._order(1)
        InventoryService.commit_for_order(order)
        bundles.set_components(self.kit, [{'code': 'LAMP', 'quantity': 3}])  # bulbs gone
        line = order.items.get()
        rma = SimpleNamespace(
            rma_number='RMA-2',
            id='y',
            order=order,
            items=[{'order_item_id': str(line.id), 'quantity': 1}],
        )
        InventoryService.restock_for_return(rma)
        self.assertEqual(self._level(self.lamp_v).quantity, 5)  # 5 - 1 + 1
        self.assertEqual(self._level(self.bulb_v).quantity, 10)  # 10 - 3 + 3

    def test_a_bundle_that_counts_no_stock_takes_none_anywhere(self):
        self.kit.track_inventory = False
        self.kit.save()
        InventoryService.set_quantity(self.bulb_v, self.main, 0)
        self.assertEqual(product_availability(self.kit), 'in_stock')
        self._order(2)  # the cart and checkout let it through
        self.assertEqual(self._level(self.lamp_v).reserved_quantity, 0)
