"""A draft is not converted into an order for a country its book may not be sold in (v0.205.0)."""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from djmoney.money import Money

from core.hooks import MorpheusEvents, hook_registry
from core.sale_countries import CountryNeeded, NotSoldInCountry, SaleRule
from morpheus.core import ToolError
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.draft_orders import services
from plugins.installed.draft_orders.agent_tools import (
    convert_draft_tool,
    send_payment_link_tool,
    set_draft_country_tool,
)
from plugins.installed.draft_orders.models import DraftOrder, DraftOrderLine
from plugins.installed.orders.models import Order

EVENT = MorpheusEvents.PRODUCT_SALE_COUNTRIES


class DraftSaleCountryTests(TestCase):
    def setUp(self):
        book = Product.objects.create(
            name='Styles', slug='styles', sku='STY',
            price=Money(Decimal('12.00'), 'USD'), status='active',
        )  # fmt: skip
        variant = ProductVariant.objects.create(
            product=book, name='Paperback', sku='STY-PB', price=Money(Decimal('12.00'), 'USD')
        )
        saved = list(hook_registry._handlers.get(EVENT, []))
        self.addCleanup(lambda: hook_registry._handlers.__setitem__(EVENT, saved))
        hook_registry._handlers[EVENT] = []
        restricted = str(book.pk)

        def handler(value, product_id=None, **_):
            return SaleRule('only', frozenset({'US'})) if product_id == restricted else value

        hook_registry.register(EVENT, handler)
        self.draft = DraftOrder.objects.create(customer_email='buyer@example.com')
        DraftOrderLine.objects.create(
            draft=self.draft, variant=variant, product_name='Styles', sku='STY-PB',
            unit_price=Money(Decimal('12.00'), 'USD'), quantity=1,
        )  # fmt: skip
        services.recalc(self.draft)

    def _address(self, country):
        self.draft.shipping_address = {'line1': '1 Main St', 'country': country}
        self.draft.save(update_fields=['shipping_address'])

    def test_draft_conversion_refuses(self):
        self._address('DE')
        with self.assertRaises(NotSoldInCountry):
            services.convert_to_order(self.draft)
        self.assertFalse(Order.objects.exists())
        self.draft.refresh_from_db()
        self.assertNotEqual(self.draft.status, 'converted')

    def test_draft_without_a_country_is_refused(self):
        self._address('')
        with self.assertRaises(CountryNeeded):
            services.convert_to_order(self.draft)

    def test_draft_to_the_us_converts(self):
        self._address('US')
        order = services.convert_to_order(self.draft)
        self.assertEqual(order.items.count(), 1)

    def test_staff_set_the_country_and_convert(self):
        url = f'/dashboard/draft-orders/{self.draft.number}/'
        self.client.post(f'{url}country/', {'country': 'US'})
        self.draft.refresh_from_db()
        self.assertFalse(self.draft.shipping_address.get('country'))  # not staff

        staff = get_user_model().objects.create_superuser(
            username='s', email='s@example.test', password='x'
        )
        self.client.force_login(staff)
        self.client.post(f'{url}country/', {'country': 'US'})
        self.assertContains(self.client.get(url), '<option value="US" selected>')
        self.draft.refresh_from_db()
        self.assertEqual(services.convert_to_order(self.draft).shipping_address['country'], 'US')

    def test_lindas_tools(self):
        for tool in (convert_draft_tool, send_payment_link_tool):
            with self.assertRaises(ToolError):
                tool.handler(number=self.draft.number)
        self.assertTrue(set_draft_country_tool.requires_approval)
        with self.assertRaises(ToolError):
            set_draft_country_tool.handler(number=self.draft.number, country='Narnia')
        set_draft_country_tool.handler(number=self.draft.number, country='US')
        self.draft.refresh_from_db()
        self.assertEqual(self.draft.shipping_address['country'], 'US')
