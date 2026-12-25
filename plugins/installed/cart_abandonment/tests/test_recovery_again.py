"""Cart recovery after the first time (v0.238.5): a cart refilled later is
reminded again, an old cart gets one email at most, and the email's link opens
the cart on another device."""

from __future__ import annotations

from datetime import timedelta

from django.core import mail
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from djmoney.money import Money

from plugins.installed.cart_abandonment import services, tasks
from plugins.installed.catalog.models import Product
from plugins.installed.consent.models import ConsentLog
from plugins.installed.customers.models import Customer
from plugins.installed.orders.models import Cart, CartItem


@override_settings(DEFAULT_FROM_EMAIL='store@example.test')
class RecoveryAgainTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Lamp', slug='ra-lamp', sku='RA-L', price=Money(20, 'USD'), status='active'
        )
        self.other = Product.objects.create(
            name='Mug', slug='ra-mug', sku='RA-M', price=Money(5, 'USD'), status='active'
        )
        self.customer = Customer.objects.create_user(
            email='buyer@example.test', username='ra-buyer', password='x'
        )
        ConsentLog.objects.create(customer=self.customer, session_key='s', marketing=True)

    def _cart(self, *, minutes_ago, sent=None, customer='me', metadata=None):
        meta = dict(metadata or {})
        when = timezone.now() - timedelta(minutes=minutes_ago)
        meta['abandoned_emitted'] = when.isoformat()
        if sent is not None:
            meta['recovery_drip_sent'] = sent
        cart = Cart.objects.create(
            customer=self.customer if customer == 'me' else customer, metadata=meta
        )
        item = CartItem.objects.create(
            cart=cart, product=self.product, quantity=1, unit_price=Money(20, 'USD')
        )
        CartItem.objects.filter(pk=item.pk).update(added_at=when - timedelta(minutes=5))
        Cart.objects.filter(pk=cart.pk).update(updated_at=when)
        return cart

    def test_an_old_cart_gets_one_email_not_three(self):
        self._cart(minutes_ago=4400)  # past all three delays (60, 1440, 4320)
        tasks.send_cart_recovery_drip()
        self.assertEqual(len(mail.outbox), 1)
        tasks.send_cart_recovery_drip()
        self.assertEqual(len(mail.outbox), 1)

    def test_a_cart_abandoned_weeks_ago_gets_nothing(self):
        cart = self._cart(minutes_ago=60 * 24 * 30)
        tasks.send_cart_recovery_drip()
        self.assertEqual(mail.outbox, [])
        cart.refresh_from_db()
        self.assertEqual(sorted(cart.metadata['recovery_drip_sent']), [0, 1, 2])

    def test_a_cart_filled_again_is_reminded_again(self):
        cart = self._cart(minutes_ago=60 * 24 * 20, sent=[0, 1, 2])
        item = CartItem.objects.create(
            cart=cart, product=self.other, quantity=1, unit_price=Money(5, 'USD')
        )
        CartItem.objects.filter(pk=item.pk).update(added_at=timezone.now() - timedelta(minutes=90))
        tasks.scan_abandoned_carts()
        cart.refresh_from_db()
        self.assertEqual(cart.metadata.get('recovery_drip_sent', []), [])
        stamp = dict(cart.metadata)
        stamp['abandoned_emitted'] = (timezone.now() - timedelta(minutes=61)).isoformat()
        Cart.objects.filter(pk=cart.pk).update(metadata=stamp)
        tasks.send_cart_recovery_drip()
        self.assertEqual(len(mail.outbox), 1)

    def test_no_reminder_while_the_shopper_is_back_at_the_cart(self):
        cart = self._cart(minutes_ago=70)
        CartItem.objects.create(
            cart=cart, product=self.other, quantity=1, unit_price=Money(5, 'USD')
        )  # added just now
        tasks.send_cart_recovery_drip()
        self.assertEqual(mail.outbox, [])

    def test_the_link_opens_a_guest_cart_in_another_browser(self):
        cart = self._cart(
            minutes_ago=70, customer=None, metadata={'checkout_email': 'guest@example.test'}
        )
        Cart.objects.filter(pk=cart.pk).update(session_key='the-first-browser')
        ConsentLog.objects.create(session_key='the-first-browser', marketing=True)
        tasks.send_cart_recovery_drip()
        self.assertEqual(len(mail.outbox), 1)
        url = services.recovery_cart_url(cart)
        self.assertIn(url, mail.outbox[0].body)

        client = Client()
        response = client.get('/' + url.split('://', 1)[-1].split('/', 1)[-1])
        self.assertEqual(response.status_code, 302)
        self.assertEqual(client.session['cart_id'], str(cart.pk))
        cart.refresh_from_db()
        self.assertEqual(cart.session_key, client.session.session_key)

    def test_an_empty_cart_in_this_browser_makes_way_for_the_recovered_one(self):
        from plugins.installed.orders.services import CartService

        cart = self._cart(minutes_ago=70, customer=None)
        Cart.objects.filter(pk=cart.pk).update(session_key='the-first-browser')
        client = Client()
        session = client.session
        session.save()
        empty = Cart.objects.create(session_key=session.session_key)
        session['cart_id'] = str(empty.pk)
        session.save()

        client.get('/' + services.recovery_cart_url(cart).split('://', 1)[-1].split('/', 1)[-1])

        self.assertEqual(client.session['cart_id'], str(cart.pk))
        self.assertFalse(Cart.objects.filter(pk=empty.pk).exists())
        found = CartService.get_or_create_cart(session_key=client.session.session_key)
        self.assertEqual(found.pk, cart.pk)

    def test_a_filled_cart_in_this_browser_is_kept(self):
        cart = self._cart(minutes_ago=70, customer=None)
        Cart.objects.filter(pk=cart.pk).update(session_key='the-first-browser')
        client = Client()
        session = client.session
        session.save()
        mine = Cart.objects.create(session_key=session.session_key)
        CartItem.objects.create(
            cart=mine, product=self.other, quantity=1, unit_price=Money(5, 'USD')
        )

        client.get('/' + services.recovery_cart_url(cart).split('://', 1)[-1].split('/', 1)[-1])

        cart.refresh_from_db()
        self.assertEqual(cart.session_key, 'the-first-browser')
        self.assertTrue(Cart.objects.filter(pk=mine.pk).exists())

    def test_a_forged_link_opens_nothing(self):
        client = Client()
        response = client.get('/cart-recovery/open/not-a-token/')
        self.assertEqual(response.status_code, 302)
        self.assertNotIn('cart_id', client.session)

    def test_a_customers_cart_is_never_handed_to_the_link_holder(self):
        cart = self._cart(minutes_ago=70)
        client = Client()
        client.get('/' + services.recovery_cart_url(cart).split('://', 1)[-1].split('/', 1)[-1])
        self.assertNotIn('cart_id', client.session)
