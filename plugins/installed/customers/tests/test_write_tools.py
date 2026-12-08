"""Linda changes a customer's record, and what she may not (v0.212.0)."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase

from morpheus.core import ToolError
from plugins.installed.customers import write_tools as t
from plugins.installed.customers.agent_tools import customers_get_tool
from plugins.installed.customers.models import Address

WHERE = {
    'first_name': 'A', 'last_name': 'B', 'address_line1': '1 Way', 'city': 'Split',
    'postal_code': '21000', 'country': 'hr',
}  # fmt: skip


class CustomerToolTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='q', email='q@example.com', password='x', accepts_marketing=True
        )

    def test_every_tool_asks_first(self):
        for tool in (
            t.customers_create_tool,
            t.customers_update_tool,
            t.customers_save_address_tool,
            t.customers_delete_address_tool,
        ):
            self.assertTrue(tool.requires_approval, tool.name)

    def test_create(self):
        t.customers_create_tool.handler(email='New@Example.com', first_name='N')
        user = get_user_model().objects.get(email='new@example.com')
        self.assertFalse(user.has_usable_password() or user.accepts_marketing or user.is_verified)
        for bad in ('Q@example.com', 'nobody'):
            with self.assertRaises(ToolError):
                t.customers_create_tool.handler(email=bad)

    def test_update(self):
        t.customers_update_tool.handler(email='q@example.com', phone='1')
        self.user.refresh_from_db()
        self.assertEqual((self.user.phone, self.user.accepts_marketing), ('1', True))
        with self.assertRaises(ToolError):
            t.customers_update_tool.handler(email='q@example.com', phone='1' * 500)

    def test_what_stays_a_persons(self):
        # Through invoke, as an agent calls it: an argument outside the schema does nothing.
        t.customers_update_tool.invoke(
            {'email': 'q@example.com', 'phone': '2', 'is_staff': True, 'is_verified': True}
        )
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_staff or self.user.is_verified)
        self.user.is_staff = True
        self.user.save()
        with self.assertRaises(ToolError):
            t.customers_update_tool.handler(email='q@example.com', phone='3')

    def test_addresses(self):
        out = t.customers_save_address_tool.handler(email='q@example.com', **WHERE).output
        seen = customers_get_tool.handler(email='q@example.com').output['addresses'][0]
        self.assertEqual((seen['id'], seen['line1'], seen['country']), (out['id'], '1 Way', 'HR'))
        t.customers_save_address_tool.handler(
            email='q@example.com', address_id=out['id'], city='Zadar'
        )
        self.assertEqual(Address.objects.get().city, 'Zadar')
        for bad in ({**WHERE, 'country': 'Croatia'}, {**WHERE, 'city': ''}, {'city': 'X'}):
            with self.assertRaises(ToolError, msg=bad):
                t.customers_save_address_tool.handler(email='q@example.com', **bad)
        other = get_user_model().objects.create_user(username='o', email='o@example.com')
        with self.assertRaises(ToolError):  # somebody else's
            t.customers_delete_address_tool.handler(email=other.email, address_id=out['id'])
        t.customers_delete_address_tool.handler(email='q@example.com', address_id=out['id'])
        self.assertFalse(Address.objects.exists())
