"""The doors to order editing: the order page's screen, Linda's tool, the email.

The engine is ``orders/editing.py`` (``test_editing.py``). Here: who may open
the screen, what its form posts, that Linda's ``orders.edit_lines`` does the
same thing and waits for approval, and that the customer is told only when the
person editing asked for it.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.template.loader import get_template
from django.test import TestCase
from djmoney.money import Money

from core.agents.registry import agent_registry
from core.agents.tools import ToolError
from plugins.installed.catalog.models import Product
from plugins.installed.orders.models import Order
from plugins.installed.orders.services import CartService, OrderService
from plugins.testing import set_app_settings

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


class _Placed(TestCase):
    def setUp(self):
        self.mug = Product.objects.create(
            name='Mug', slug='screen-mug', sku='SCREEN-MUG', status='active', price=10
        )
        self.cap = Product.objects.create(
            name='Cap', slug='screen-cap', sku='SCREEN-CAP', status='active', price=20
        )
        Product.objects.create(
            name='Pin', slug='screen-pin', sku='SCREEN-PIN', status='active', price=7
        )
        cart = CartService.get_or_create_cart(session_key='screen-session')
        CartService.add_item(cart, str(self.mug.id), quantity=2)
        CartService.add_item(cart, str(self.cap.id), quantity=1)
        self.order = OrderService.create_from_cart(cart, 'c@example.com', _ADDR, _ADDR)
        Order.objects.filter(pk=self.order.pk).update(payment_gateway='cod')
        self.order = Order.objects.get(pk=self.order.pk)
        self.url = f'/dashboard/order-items/{self.order.order_number}/edit/'

    def _staff(self, username='editor', **extra):
        user = get_user_model().objects.create_user(
            username=username, password='x', is_staff=True, **extra
        )
        self.client.force_login(user)
        return user

    def _line(self, sku):
        return self.order.items.get(sku=sku)

    def _lines(self):
        return sorted((i.sku, i.quantity) for i in self.order.items.all())


class WhoMayEditTests(_Placed):
    def test_a_visitor_is_sent_to_sign_in(self):
        for method in (self.client.get, self.client.post):
            response = method(self.url)
            self.assertEqual(response.status_code, 302)
            self.assertIn('login', response['Location'])
        self.assertEqual(self._lines(), [('SCREEN-CAP', 1), ('SCREEN-MUG', 2)])

    def test_a_customer_account_is_not_staff(self):
        shopper = get_user_model().objects.create_user(username='shopper', password='x')
        self.client.force_login(shopper)
        self.assertEqual(self.client.post(self.url, {'qty_x': 0}).status_code, 302)
        self.assertEqual(self._lines(), [('SCREEN-CAP', 1), ('SCREEN-MUG', 2)])

    def test_staff_get_the_form(self):
        self._staff()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-order-edit-form')
        self.assertContains(response, f'name="qty_{self._line("SCREEN-MUG").pk}"')

    def test_a_role_without_the_order_capability_is_refused_once_roles_are_enforced(self):
        from plugins.installed.rbac.models import Role
        from plugins.installed.rbac.services import grant
        from plugins.registry import app_registry

        Role.ensure_system_roles()
        user = self._staff('content')
        grant(user, 'content_editor')
        rbac = app_registry.get('rbac')

        def mode(value):
            rbac.set_config('enforcement_mode', value)
            rbac.invalidate_config_cache()

        self.addCleanup(mode, 'log')
        mode('enforce')
        response = self.client.post(self.url, {f'qty_{self._line("SCREEN-CAP").pk}': 0})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self._lines(), [('SCREEN-CAP', 1), ('SCREEN-MUG', 2)])


class ScreenTests(_Placed):
    def test_the_form_changes_the_order_and_goes_back_to_it(self):
        self._staff()
        response = self.client.post(
            self.url,
            {
                f'qty_{self._line("SCREEN-MUG").pk}': '3',
                f'qty_{self._line("SCREEN-CAP").pk}': '0',
                'add_sku_0': 'screen-pin',
                'add_qty_0': '2',
                'shipping': '0.00',
                'note': 'Rang to change it',
            },
        )
        self.assertRedirects(
            response, f'/dashboard/orders/{self.order.order_number}/', fetch_redirect_response=False
        )
        self.assertEqual(self._lines(), [('SCREEN-MUG', 3), ('SCREEN-PIN', 2)])
        self.assertEqual(Order.objects.get(pk=self.order.pk).total, _usd(44))

    def test_a_refusal_is_shown_and_nothing_changes(self):
        self._staff()
        response = self.client.post(self.url, {'add_sku_0': 'NO-SUCH', 'add_qty_0': '1'})
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Nothing on sale has the SKU NO-SUCH', status_code=400)
        self.assertEqual(self._lines(), [('SCREEN-CAP', 1), ('SCREEN-MUG', 2)])

    def test_an_order_that_cannot_be_edited_says_why_and_offers_no_form(self):
        self._staff()
        Order.objects.filter(pk=self.order.pk).update(payment_status='paid')
        response = self.client.get(self.url)
        self.assertContains(response, 'data-edit-reason')
        self.assertNotContains(response, 'data-order-edit-form')

    def test_the_order_page_links_to_the_screen_only_while_the_order_can_be_edited(self):
        self._staff(is_superuser=True)
        page = f'/dashboard/orders/{self.order.order_number}/'
        self.assertContains(self.client.get(page), self.url)

        Order.objects.filter(pk=self.order.pk).update(payment_status='paid')
        self.assertNotContains(self.client.get(page), 'data-order-edit-link')

    def test_the_tick_decides_whether_the_customer_is_emailed(self):
        self._staff()
        seen = []
        from morpheus.core import MorpheusEvents, hook_registry

        before = list(hook_registry._handlers.get(MorpheusEvents.ORDER_EDITED, []))
        self.addCleanup(hook_registry._handlers.__setitem__, MorpheusEvents.ORDER_EDITED, before)
        hook_registry._handlers[MorpheusEvents.ORDER_EDITED] = []
        hook_registry.register(MorpheusEvents.ORDER_EDITED, lambda **kw: seen.append(kw['notify']))

        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url, {f'qty_{self._line("SCREEN-MUG").pk}': '1', 'notify': 'on'})
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.url, {f'qty_{self._line("SCREEN-MUG").pk}': '2'})
        self.assertEqual(seen, [True, False])


class LindaToolTests(_Placed):
    def _tool(self):
        return agent_registry.get_tool('orders.edit_lines')

    def test_it_is_a_write_that_waits_for_the_merchants_yes(self):
        tool = self._tool()
        self.assertTrue(tool.requires_approval)
        self.assertEqual(tool.scopes, ['orders.write'])

    def test_it_changes_lines_by_sku(self):
        result = self._tool().invoke(
            {
                'order_number': self.order.order_number,
                'lines': [{'sku': 'SCREEN-CAP', 'quantity': 0}],
                'add': [{'sku': 'SCREEN-PIN', 'quantity': 1}],
                'notify': False,
            }
        )
        self.assertEqual(self._lines(), [('SCREEN-MUG', 2), ('SCREEN-PIN', 1)])
        self.assertEqual(result.output['previous_total'], '40.00')
        self.assertEqual(result.output['total'], '27.00')
        self.assertIs(result.output['customer_emailed'], False)

    def test_a_refusal_reaches_her_as_the_reason(self):
        Order.objects.filter(pk=self.order.pk).update(payment_status='paid')
        with self.assertRaises(ToolError) as refused:
            self._tool().invoke(
                {
                    'order_number': self.order.order_number,
                    'lines': [{'sku': 'SCREEN-CAP', 'quantity': 0}],
                }
            )
        self.assertIn('paid', str(refused.exception))

    def test_an_unknown_line_or_order_is_an_error(self):
        with self.assertRaises(ToolError):
            self._tool().invoke({'order_number': 'MRP00000000', 'lines': []})
        with self.assertRaises(ToolError):
            self._tool().invoke(
                {'order_number': self.order.order_number, 'lines': [{'sku': 'NOPE', 'quantity': 1}]}
            )


class EmailTests(_Placed):
    def test_the_customer_is_told_only_when_asked(self):
        from core.emails import handlers

        with mock.patch.object(handlers, '_send') as send:
            handlers.on_order_edited(
                order=self.order, changes=[], previous_total=_usd(40), notify=False
            )
            send.assert_not_called()
            handlers.on_order_edited(
                order=self.order,
                changes=[{'sku': 'SCREEN-CAP', 'name': 'Cap', 'before': 1, 'after': 0}],
                previous_total=_usd(40),
                notify=True,
                note='As agreed by phone',
            )
        sent = send.call_args.kwargs
        self.assertEqual(sent['template_base'], 'emails/order_edited')
        self.assertEqual(sent['to'], 'c@example.com')
        self.assertEqual(sent['ctx']['previous_total'], _usd(40))

    def test_the_email_lists_what_changed_and_the_new_total(self):
        ctx = {
            'order': self.order,
            'changes': [{'sku': 'SCREEN-CAP', 'name': 'Cap', 'before': 1, 'after': 0}],
            'previous_total': _usd(55),
            'note': 'As agreed by phone',
            'track_url': 'https://shop.example/order/confirmation/x/',
            'order_links': [{'label': 'Pay for your order', 'url': 'https://shop.example/pay/t/'}],
        }
        for name in ('emails/order_edited.txt', 'emails/order_edited.html'):
            with self.subTest(template=name):
                body = get_template(name).render(ctx)
                self.assertIn(self.order.order_number, body)
                self.assertIn('Cap', body)
                self.assertIn('As agreed by phone', body)
                self.assertIn('https://shop.example/pay/t/', body)
                self.assertIn('55.00', body)

    def test_the_note_is_plain_text_in_the_plain_text_email(self):
        ctx = {
            'order': self.order,
            'changes': [],
            'previous_total': _usd(55),
            'note': "Tom & Ann's order <as agreed>",
        }
        self.assertIn(
            "Tom & Ann's order <as agreed>", get_template('emails/order_edited.txt').render(ctx)
        )
        # The HTML one still escapes it.
        self.assertIn('Tom &amp; Ann', get_template('emails/order_edited.html').render(ctx))

    def test_the_setting_is_what_an_edit_does_unless_told(self):
        from plugins.installed.orders.editing import notify_default

        self.assertTrue(notify_default())
        set_app_settings(self, 'orders', order_edit_email=False)
        self.assertFalse(notify_default())
