"""Editing the lines of a placed order (A10b, v0.201.0).

A customer who ordered cash on delivery rings before the parcel leaves: one more
of this, none of that. Until now the order had to be cancelled and placed again.
``orders.editing.edit_order`` changes the lines of an order nobody has paid and
nothing was sent from, keeps what the customer agreed (a line's price, the
order's discount in proportion to what stays), prices what is added at today's
price, and says no to everything it cannot do safely.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.orders.editing import (
    EditError,
    edit_order,
    editable_lines,
    editable_reason,
)
from plugins.installed.orders.models import Fulfillment, Order, Refund
from plugins.installed.orders.services import CartService, OrderService

_ADDR = {
    'first_name': 'A',
    'last_name': 'B',
    'address_line_1': '1 St',
    'city': 'Town',
    'postal_code': '11000',
    'country': 'US',
}


def _usd(n):
    return Money(Decimal(str(n)), 'USD')


def _only(test, event, handler=None):
    """Leave ``handler`` (or nothing) as the one answer to ``event`` for this
    test, and put the real subscribers back after it."""
    before = list(hook_registry._handlers.get(event, []))
    test.addCleanup(hook_registry._handlers.__setitem__, event, before)
    hook_registry._handlers[event] = []
    if handler is not None:
        hook_registry.register(event, handler)


class _Placed(TestCase):
    """An unpaid order of 2 mugs at 10 and 1 cap at 20, as checkout places it."""

    def setUp(self):
        self.mug = Product.objects.create(
            name='Mug', slug='edit-mug', sku='EDIT-MUG', status='active', price=10
        )
        self.cap = Product.objects.create(
            name='Cap', slug='edit-cap', sku='EDIT-CAP', status='active', price=20
        )
        self.pin = Product.objects.create(
            name='Pin', slug='edit-pin', sku='EDIT-PIN', status='active', price=7
        )
        cart = CartService.get_or_create_cart(session_key='edit-session')
        CartService.add_item(cart, str(self.mug.id), quantity=2)
        CartService.add_item(cart, str(self.cap.id), quantity=1)
        self.order = OrderService.create_from_cart(cart, 'c@example.com', _ADDR, _ADDR)
        # No tax app answer unless a test gives one.
        _only(self, MorpheusEvents.ORDER_TAX_QUOTE)

    def _line(self, sku):
        return self.order.items.get(sku=sku)

    def _fresh(self):
        return Order.objects.get(pk=self.order.pk)

    def _set(self, **fields):
        Order.objects.filter(pk=self.order.pk).update(**fields)
        self.order = self._fresh()


class LinesTests(_Placed):
    def test_a_line_can_be_taken_off(self):
        self.assertEqual(self.order.total, _usd(40))

        done = edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})

        order = self._fresh()
        self.assertEqual([(i.sku, i.quantity) for i in order.items.all()], [('EDIT-MUG', 2)])
        self.assertEqual((order.subtotal, order.total), (_usd(20), _usd(20)))
        self.assertEqual(done.previous_total, _usd(40))
        self.assertEqual(
            done.changes, [{'sku': 'EDIT-CAP', 'name': 'Cap', 'before': 1, 'after': 0}]
        )

    def test_more_units_of_a_line_keep_the_price_the_customer_agreed(self):
        Product.objects.filter(pk=self.mug.pk).update(price=15)

        edit_order(self.order, quantities={self._line('EDIT-MUG').pk: 3})

        line = self._line('EDIT-MUG')
        self.assertEqual(
            (line.quantity, line.unit_price, line.total_price), (3, _usd(10), _usd(30))
        )
        self.assertEqual(self._fresh().total, _usd(50))

    def test_something_added_costs_what_it_costs_today(self):
        edit_order(self.order, add=[{'sku': 'edit-pin', 'quantity': 2}])

        line = self._line('EDIT-PIN')
        self.assertEqual((line.quantity, line.unit_price, line.product_name), (2, _usd(7), 'Pin'))
        self.assertEqual(self._fresh().total, _usd(54))

    def test_adding_what_the_order_already_holds_is_more_of_that_line(self):
        Product.objects.filter(pk=self.cap.pk).update(price=25)

        edit_order(self.order, add=[{'sku': 'EDIT-CAP', 'quantity': 1}])

        self.assertEqual(self.order.items.filter(sku='EDIT-CAP').count(), 1)
        line = self._line('EDIT-CAP')
        self.assertEqual((line.quantity, line.unit_price), (2, _usd(20)))

    def test_a_variant_is_added_by_its_own_sku(self):
        shirt = Product.objects.create(
            name='Shirt', slug='edit-shirt', sku='EDIT-SHIRT', status='active', price=30
        )
        for size in ('S', 'L'):
            ProductVariant.objects.create(
                product=shirt, name=size, sku=f'EDIT-SHIRT-{size}', price=_usd(30)
            )

        with self.assertRaises(EditError) as refused:
            edit_order(self.order, add=[{'sku': 'EDIT-SHIRT', 'quantity': 1}])
        self.assertIn('several versions', str(refused.exception))

        edit_order(self.order, add=[{'sku': 'EDIT-SHIRT-L', 'quantity': 1}])
        line = self._line('EDIT-SHIRT-L')
        self.assertEqual((line.variant_name, line.unit_price), ('L', _usd(30)))

    def test_a_product_sold_in_one_form_is_added_as_checkout_files_it(self):
        from plugins.installed.catalog.variants import ensure_stock_variant

        # The row that counts its stock shares the product's SKU.
        counted = ensure_stock_variant(self.pin)
        self.assertEqual(counted.sku, 'EDIT-PIN')
        edit_order(self.order, add=[{'sku': 'EDIT-PIN', 'quantity': 1}])
        line = self._line('EDIT-PIN')
        self.assertIsNone(line.variant_id)
        self.assertEqual(line.variant_name, '')

    def test_the_timeline_says_what_changed(self):
        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0}, note='Rang to change it')

        event = self.order.events.filter(event_type='ORDER_EDITED').get()
        self.assertIn('Cap: 1 → 0', event.message)
        self.assertIn('40.00 USD → 20.00 USD', event.message)
        self.assertIn('Rang to change it', event.message)

    def test_the_event_fires_after_the_edit_is_saved(self):
        seen = []
        _only(self, MorpheusEvents.ORDER_EDITED, lambda **kw: seen.append(kw))

        with self.captureOnCommitCallbacks(execute=True):
            edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0}, notify=False)

        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]['previous_total'], _usd(40))
        self.assertEqual(seen[0]['changes'][0]['sku'], 'EDIT-CAP')
        self.assertIs(seen[0]['notify'], False)


class PriceTests(_Placed):
    def test_the_discount_stays_in_proportion_to_what_stays(self):
        self._set(discount_total=_usd(4), total=_usd(36))

        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})

        order = self._fresh()
        # Half the goods stay, so half the discount does.
        self.assertEqual((order.discount_total, order.total), (_usd(2), _usd(18)))

    def test_what_is_added_gets_none_of_the_orders_discount(self):
        self._set(discount_total=_usd(4), total=_usd(36))

        edit_order(self.order, add=[{'sku': 'EDIT-PIN', 'quantity': 1}])

        order = self._fresh()
        self.assertEqual((order.discount_total, order.total), (_usd(4), _usd(43)))

    def test_taking_off_what_an_edit_added_leaves_the_discount_where_it_was(self):
        # The discount was given on the mugs and the cap. A pin added later
        # carries none of it, so taking the pin off again takes none away.
        self._set(discount_total=_usd(4), total=_usd(36))

        edit_order(self.order, add=[{'sku': 'EDIT-PIN', 'quantity': 2}])
        self.assertEqual(self._fresh().total, _usd(50))

        edit_order(self.order, quantities={self._line('EDIT-PIN').pk: 0})
        order = self._fresh()
        self.assertEqual((order.discount_total, order.total), (_usd(4), _usd(36)))

    def test_more_units_of_a_line_and_then_fewer_keep_the_discount_on_the_first_ones(self):
        self._set(discount_total=_usd(4), total=_usd(36))
        mug = self._line('EDIT-MUG')

        edit_order(self.order, quantities={mug.pk: 5})
        self.assertEqual(self._fresh().discount_total, _usd(4))
        edit_order(self.order, quantities={mug.pk: 2})
        self.assertEqual(self._fresh().discount_total, _usd(4))
        # One of the two discounted mugs goes: a quarter of the goods it was given on.
        edit_order(self.order, quantities={mug.pk: 1})
        order = self._fresh()
        self.assertEqual((order.discount_total, order.total), (_usd(3), _usd(27)))

    def test_shipping_stays_as_placed_unless_another_amount_is_given(self):
        self._set(shipping_total=_usd(5), total=_usd(45))

        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})
        self.assertEqual(self._fresh().total, _usd(25))

        edit_order(self.order, shipping='0')
        order = self._fresh()
        self.assertEqual((order.shipping_total, order.total), (_usd(0), _usd(20)))

    def test_what_the_total_held_on_top_of_its_parts_stays(self):
        # A named extra (a pledge) is in the total and in none of the four parts.
        self._set(total=_usd(41), metadata={'extras': [{'label': 'Tree', 'amount': '1.00'}]})

        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})

        order = self._fresh()
        self.assertEqual(order.total, _usd(21))
        self.assertEqual(order.metadata['extras'], [{'label': 'Tree', 'amount': '1.00'}])

    def test_tax_is_what_the_tax_app_says_for_the_new_lines(self):
        asked = {}

        def quote(value, lines=None, discount=None, shipping=None, address=None, **_):
            asked.update(lines=lines, discount=discount, shipping=shipping, address=address)
            return {
                'tax': _usd(4),
                'tax_lines': [{'label': 'VAT 20%', 'amount': '4.00'}],
                'tax_included': [],
            }

        _only(self, MorpheusEvents.ORDER_TAX_QUOTE, quote)
        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})

        order = self._fresh()
        self.assertEqual((order.tax_total, order.total), (_usd(4), _usd(24)))
        self.assertEqual(order.metadata['tax_lines'], [{'label': 'VAT 20%', 'amount': '4.00'}])
        self.assertEqual([line.sku for line in asked['lines']], ['EDIT-MUG'])
        self.assertEqual(asked['address']['country'], 'US')

    def test_tax_inside_the_prices_is_kept_for_the_invoice_only(self):
        self._set(metadata={'tax_lines': [{'label': 'Old', 'amount': '9.00'}]})
        _only(
            self,
            MorpheusEvents.ORDER_TAX_QUOTE,
            lambda value, **_: {
                'tax': None,
                'tax_lines': [],
                'tax_included': [{'label': 'VAT 20%', 'amount': '3.33'}],
            },
        )

        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})

        order = self._fresh()
        self.assertEqual((order.tax_total, order.total), (_usd(0), _usd(20)))
        self.assertEqual(order.metadata['tax_included'], [{'label': 'VAT 20%', 'amount': '3.33'}])
        self.assertNotIn('tax_lines', order.metadata)

    def test_a_tax_app_that_fails_stops_the_edit(self):
        def broken(value, **_):
            raise RuntimeError('rates table is gone')

        _only(self, MorpheusEvents.ORDER_TAX_QUOTE, broken)
        with self.assertRaises(RuntimeError):
            edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})
        self.assertEqual(self.order.items.count(), 2)


class RefusalTests(_Placed):
    def _refused(self, **changes):
        changes = changes or {'quantities': {self._line('EDIT-CAP').pk: 0}}
        with self.assertRaises(EditError) as refused:
            edit_order(self.order, **changes)
        # Nothing was changed.
        self.assertEqual(
            sorted((i.sku, i.quantity) for i in self.order.items.all()),
            [('EDIT-CAP', 1), ('EDIT-MUG', 2)],
        )
        return str(refused.exception)

    def test_a_paid_order_keeps_its_lines(self):
        for paid in ('paid', 'authorized', 'partially_refunded'):
            with self.subTest(payment_status=paid):
                self._set(payment_status=paid)
                self.assertIn('paid, or its card is held', self._refused())

    def test_a_card_hold_that_was_given_back_is_unpaid_again(self):
        self._set(payment_status='released')
        self.assertEqual(editable_reason(self.order), '')

    def test_an_order_that_is_shipped_or_cancelled_keeps_its_lines(self):
        for status in ('shipped', 'delivered', 'cancelled', 'refunded', 'fulfilled'):
            with self.subTest(status=status):
                self._set(status=status)
                self.assertIn('cannot be edited', self._refused())

    def test_an_order_with_a_parcel_keeps_its_lines(self):
        Fulfillment.objects.create(order=self.order, status='in_transit')
        self.assertIn('parcel', self._refused())

    def test_an_exchange_order_keeps_its_lines(self):
        self._set(source='exchange')
        self.assertIn('exchange', self._refused())

    def test_an_order_partly_paid_with_store_credit_keeps_its_lines(self):
        self._set(metadata={'store_credit_used': '5.00'})
        self.assertIn('store credit', self._refused())

    def test_an_order_with_a_refund_on_record_keeps_its_lines(self):
        Refund.objects.create(order=self.order, amount=_usd(5), reason='customer_request')
        self.assertIn('refund', self._refused())

    def test_an_app_can_say_why_an_order_must_stay_as_it_is(self):
        _only(
            self,
            MorpheusEvents.ORDER_EDIT_BLOCKERS,
            lambda value, order=None, **_: [*value, 'This order is split between vendors.'],
        )
        self.assertEqual(self._refused(), 'This order is split between vendors.')

    def test_an_app_that_cannot_answer_is_a_no(self):
        def broken(value, **_):
            raise RuntimeError('ledger is gone')

        _only(self, MorpheusEvents.ORDER_EDIT_BLOCKERS, broken)
        self.assertIn('could not be checked', self._refused())

    def test_an_edit_that_changes_nothing_is_refused(self):
        line = self._line('EDIT-MUG')
        self.assertEqual(self._refused(quantities={line.pk: 2}), 'Nothing was changed.')

    def test_an_order_needs_at_least_one_item(self):
        message = self._refused(
            quantities={self._line('EDIT-MUG').pk: 0, self._line('EDIT-CAP').pk: 0}
        )
        self.assertIn('at least one item', message)

    def test_bad_quantities_and_unknown_lines_are_refused(self):
        line = self._line('EDIT-MUG')
        self.assertIn('between 0 and', self._refused(quantities={line.pk: -1}))
        self.assertIn('whole number', self._refused(quantities={line.pk: 'two'}))
        self.assertIn('no longer on this order', self._refused(quantities={'nope': 1}))

    def test_only_goods_on_sale_can_be_added(self):
        Product.objects.create(
            name='Draft', slug='edit-draft', sku='EDIT-DRAFT', status='draft', price=5
        )
        Product.objects.create(
            name='E-book',
            slug='edit-ebook',
            sku='EDIT-EBOOK',
            status='active',
            price=5,
            product_type='digital',
            requires_shipping=False,
        )
        Product.objects.create(
            name='Tour',
            slug='edit-tour',
            sku='EDIT-TOUR',
            status='active',
            price=50,
            product_type='service',
        )
        for sku, said in (
            ('EDIT-DRAFT', 'Nothing on sale'),
            ('EDIT-TOUR', 'Nothing on sale'),
            ('NO-SUCH-SKU', 'Nothing on sale'),
            ('EDIT-EBOOK', 'not sent in a parcel'),
            ('', 'Type the SKU'),
        ):
            with self.subTest(sku=sku):
                self.assertIn(said, self._refused(add=[{'sku': sku, 'quantity': 1}]))

    def test_a_download_left_as_shipping_cannot_be_added(self):
        # Its own app delivers it the moment an offline order is placed,
        # whatever the "ships" switch says.
        ebook = Product.objects.create(
            name='E-book', slug='edit-ebook2', sku='EDIT-EBOOK2', status='active', price=5
        )
        Product.objects.filter(pk=ebook.pk).update(product_type='digital', requires_shipping=True)
        book = Product.objects.create(
            name='Book', slug='edit-book', sku='EDIT-BOOK', status='active', price=12
        )
        for sku, kind in (('EDIT-BOOK-PDF', 'digital'), ('EDIT-BOOK-AUDIO', 'audiobook')):
            ProductVariant.objects.create(
                product=book, name=kind, sku=sku, price=_usd(6), variant_type=kind
            )
        ProductVariant.objects.filter(product=book).update(requires_shipping=True)
        for sku in ('EDIT-EBOOK2', 'EDIT-BOOK-PDF', 'EDIT-BOOK-AUDIO'):
            with self.subTest(sku=sku):
                said = self._refused(add=[{'sku': sku, 'quantity': 1}])
                self.assertIn('not sent in a parcel', said)

    def test_a_sku_is_taken_as_typed_before_its_case_is_forgiven(self):
        Product.objects.create(
            name='Lower', slug='edit-lower', sku='edit-twin', status='active', price=3
        )
        Product.objects.create(
            name='Upper', slug='edit-upper', sku='EDIT-TWIN', status='active', price=9
        )
        # Written neither way, it could mean either: say so instead of guessing.
        said = self._refused(add=[{'sku': 'Edit-Twin', 'quantity': 1}])
        self.assertIn('More than one item answers to the SKU Edit-Twin', said)

        edit_order(self.order, add=[{'sku': 'EDIT-TWIN', 'quantity': 1}])
        self.assertEqual(self._line('EDIT-TWIN').product_name, 'Upper')

    def test_a_sku_shared_by_a_product_and_another_products_variant_is_refused(self):
        other = Product.objects.create(
            name='Other', slug='edit-other', sku='EDIT-OTHER', status='active', price=3
        )
        ProductVariant.objects.create(product=other, name='Std', sku='EDIT-PIN', price=_usd(3))
        said = self._refused(add=[{'sku': 'EDIT-PIN', 'quantity': 1}])
        self.assertIn('More than one item answers', said)

    def test_a_product_with_no_price_yet_cannot_be_added(self):
        Product.objects.create(
            name='Unpriced', slug='edit-unpriced', sku='EDIT-UNPRICED', status='active', price=0
        )
        said = self._refused(add=[{'sku': 'EDIT-UNPRICED', 'quantity': 1}])
        self.assertIn('has no price yet', said)

    def test_a_quantity_with_a_fraction_is_refused_not_cut(self):
        line = self._line('EDIT-MUG')
        self.assertIn('whole number', self._refused(quantities={line.pk: 2.7}))
        self.assertIn('whole number', self._refused(quantities={line.pk: True}))
        self.assertIn('whole number', self._refused(quantities={line.pk: Decimal('2.7')}))
        self.assertIn('whole number', self._refused(quantities={line.pk: float('nan')}))
        edit_order(self.order, quantities={line.pk: 3.0})
        self.assertEqual(self._line('EDIT-MUG').quantity, 3)

    def test_an_amount_the_order_cannot_hold_is_refused_in_words(self):
        for shipping in ('1e13', '99999999999999999'):
            with self.subTest(shipping=shipping):
                said = self._refused(shipping=shipping)
                self.assertIn('larger than an order can be', said)
        self.assertEqual(self._fresh().total, _usd(40))

    def test_a_failed_edit_leaves_the_callers_copy_as_it_was(self):
        class InsufficientStockError(RuntimeError):
            pass

        def short(value, **_):
            raise InsufficientStockError('wanted 5, available 1')

        _only(self, MorpheusEvents.ORDER_REBUILD_STOCK, short)
        notes = self.order.metadata
        self._refused(quantities={self._line('EDIT-MUG').pk: 5}, shipping='9.00')

        self.assertEqual(self.order.total, _usd(40))
        self.assertEqual(self.order.subtotal, _usd(40))
        self.assertEqual(self.order.shipping_total, _usd(0))
        self.assertIs(self.order.metadata, notes)
        # The same copy can be edited again without reloading it.
        _only(self, MorpheusEvents.ORDER_REBUILD_STOCK)
        edit_order(self.order, quantities={self._line('EDIT-MUG').pk: 3})
        self.assertEqual(self._fresh().total, _usd(50))

    def test_a_stock_failure_that_is_not_a_short_also_undoes_the_edit(self):
        def broken(value, **_):
            raise RuntimeError('a stock row could not be released')

        _only(self, MorpheusEvents.ORDER_REBUILD_STOCK, broken)
        said = self._refused(quantities={self._line('EDIT-MUG').pk: 1})
        self.assertIn('could not be updated just now', said)
        self.assertEqual(self._fresh().total, _usd(40))

    def test_a_copy_loaded_before_another_edit_is_refused_even_when_the_total_matches(self):
        # Another edit took the cap off and typed 20 for shipping: 40 again,
        # made of other parts. This copy still holds the old ones.
        self._set(discount_total=_usd(4), total=_usd(36))
        stale = self._fresh()
        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0}, shipping='18.00')
        self.assertEqual(self._fresh().total, stale.total)

        with self.assertRaises(EditError) as refused:
            edit_order(stale, quantities={self._line('EDIT-MUG').pk: 3})
        self.assertIn('changed meanwhile', str(refused.exception))
        self.assertEqual(self._line('EDIT-MUG').quantity, 2)

    def test_an_edit_is_counted_so_an_older_copy_is_known(self):
        stale = self._fresh()
        edit_order(self.order, quantities={self._line('EDIT-MUG').pk: 3})
        # Put the amounts back by hand: only the count tells the copies apart.
        Order.objects.filter(pk=self.order.pk).update(subtotal=_usd(40), total=_usd(40))

        with self.assertRaises(EditError) as refused:
            edit_order(stale, quantities={self._line('EDIT-CAP').pk: 0})
        self.assertIn('changed meanwhile', str(refused.exception))

    def test_a_product_shown_before_its_launch_cannot_be_added(self):
        from plugins.testing import set_app_settings

        Product.objects.create(
            name='Soon', slug='edit-soon', sku='EDIT-SOON', status='active', price=5, noindex=True
        )
        set_app_settings(self, 'orders', prelaunch_noindex_not_for_sale=True)
        said = self._refused(add=[{'sku': 'EDIT-SOON', 'quantity': 1}])
        self.assertIn('not on sale yet', said)

    def test_an_order_that_changed_since_it_was_loaded_is_refused(self):
        stale = self.order
        Order.objects.filter(pk=stale.pk).update(total=_usd(99))
        with self.assertRaises(EditError) as refused:
            edit_order(stale, quantities={self._line('EDIT-CAP').pk: 0})
        self.assertIn('changed meanwhile', str(refused.exception))

    def test_short_stock_undoes_the_whole_edit(self):
        class InsufficientStockError(RuntimeError):
            pass

        def short(value, **_):
            raise InsufficientStockError('wanted 5, available 1')

        _only(self, MorpheusEvents.ORDER_REBUILD_STOCK, short)
        message = self._refused(quantities={self._line('EDIT-MUG').pk: 5})
        self.assertEqual(message, 'There is not enough stock for this change.')
        self.assertEqual(self._fresh().total, _usd(40))


class WhatCannotChangeTests(_Placed):
    def test_a_download_on_the_order_stays_as_it_is(self):
        ebook = Product.objects.create(
            name='E-book',
            slug='edit-ebook-2',
            sku='EDIT-EBOOK-2',
            status='active',
            price=5,
            product_type='digital',
            requires_shipping=False,
        )
        from plugins.installed.orders.models import OrderItem

        line = OrderItem.objects.create(
            order=self.order,
            product=ebook,
            product_name='E-book',
            sku='EDIT-EBOOK-2',
            quantity=1,
            unit_price=_usd(5),
            total_price=_usd(5),
        )
        self.assertNotIn(line, editable_lines(self.order))
        with self.assertRaises(EditError) as refused:
            edit_order(self.order, quantities={line.pk: 0})
        self.assertIn('cannot be changed here', str(refused.exception))

    def test_a_promotions_gift_stays_as_it_is(self):
        from plugins.installed.orders.models import OrderItem

        gift = OrderItem.objects.create(
            order=self.order,
            product=self.pin,
            product_name='Pin',
            sku='EDIT-PIN',
            quantity=1,
            unit_price=_usd(0),
            total_price=_usd(0),
        )
        self._set(metadata={'gift_lines': [{'product_id': str(self.pin.pk), 'name': 'Pin'}]})
        self.assertNotIn(gift, editable_lines(self.order))
        with self.assertRaises(EditError):
            edit_order(self.order, quantities={gift.pk: 0})


class AfterTests(_Placed):
    def test_an_order_paid_from_a_link_gets_its_payment_window_again(self):
        self.assertNotIn('pay_by', self.order.metadata)
        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})
        self.assertIn('pay_by', self._fresh().metadata)

    def test_an_order_paid_on_delivery_needs_no_window(self):
        self._set(payment_gateway='cod')
        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})
        self.assertNotIn('pay_by', self._fresh().metadata)

    def test_what_other_apps_wrote_on_the_order_meanwhile_is_kept(self):
        # Another app stamps its key after this copy of the order was loaded.
        Order.objects.filter(pk=self.order.pk).update(metadata={'ga': {'client_id': '1.2'}})
        edit_order(self.order, quantities={self._line('EDIT-CAP').pk: 0})
        self.assertEqual(self._fresh().metadata['ga'], {'client_id': '1.2'})
