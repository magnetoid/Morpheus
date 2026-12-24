"""A guest's cart is the shopper's own after sign-in.

Django gives the session a new key at sign-in, so the cart cannot be found by the key
it was made under: the merge reads the cart the session names (``cart_id``), which
survives the change. Until v0.238.2 the cart stayed a guest cart under the old key:
the page still showed it, and ordering it answered "Cart not found".
"""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.customers.models import Customer
from plugins.installed.orders.models import Cart
from plugins.installed.orders.services import CartService


class CartFollowsSignInTests(TestCase):
    def setUp(self):
        self.book = Product.objects.create(
            name='Field Book', slug='field-book', sku='FIELD-1',
            price=Money(Decimal('12.00'), 'USD'), status='active',
        )  # fmt: skip
        self.pen = Product.objects.create(
            name='Pen', slug='pen', sku='PEN-1',
            price=Money(Decimal('3.00'), 'USD'), status='active',
        )  # fmt: skip
        self.user = Customer.objects.create_user(
            username='ana', email='ana@example.com', password=None
        )
        self.client.post(f'/cart/add/{self.book.id}/', {'quantity': 2})
        self.guest_cart = Cart.objects.get()

    def test_the_guest_cart_becomes_the_customers(self):
        before = self.client.session.session_key
        self.client.force_login(self.user)
        self.assertNotEqual(self.client.session.session_key, before)
        cart = Cart.objects.get()
        self.assertEqual(cart.customer_id, self.user.pk)
        self.assertEqual(cart.session_key, '')
        self.assertEqual(self.client.session['cart_id'], str(cart.pk))
        self.assertIn('Field Book', self.client.get('/cart/').content.decode())

    def test_it_joins_the_cart_the_customer_already_has(self):
        theirs = CartService.get_or_create_cart(customer=self.user)
        CartService.add_item(theirs, str(self.pen.id), quantity=1)
        self.client.force_login(self.user)
        cart = Cart.objects.get()
        self.assertEqual(cart.pk, theirs.pk)
        self.assertEqual(
            sorted(cart.items.values_list('product__slug', 'quantity')),
            [('field-book', 2), ('pen', 1)],
        )
        self.assertEqual(self.client.session['cart_id'], str(theirs.pk))

    def test_another_customers_cart_named_by_the_session_is_left_alone(self):
        other = Customer.objects.create_user(username='bo', email='bo@example.com', password=None)
        others_cart = CartService.get_or_create_cart(customer=other)
        session = self.client.session
        session['cart_id'] = str(others_cart.pk)
        session.save()
        self.client.force_login(self.user)
        others_cart.refresh_from_db()
        self.assertEqual(others_cart.customer_id, other.pk)
