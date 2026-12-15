"""The price-list page and Linda's tools write through one module (R5)."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase, override_settings
from djmoney.money import Money

from morpheus.core import ToolError
from plugins.installed.b2b import agent_tools
from plugins.installed.b2b.models import PriceList, PriceListItem
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.crm.models import Account
from plugins.installed.customers.models import Customer


class PriceListPageTests(TestCase):
    def setUp(self):
        self.staff = Customer.objects.create_superuser(
            email='staff@example.com', username='staff', password='x'
        )
        self.person = Customer.objects.create_user(
            email='buyer@acme.example', username='buyer', password='x'
        )
        self.book = Product.objects.create(
            name='Atlas', slug='atlas', sku='AT', status='active', price=20
        )
        self.paper = ProductVariant.objects.create(
            product=self.book, name='Paperback', sku='AT-PB', price=Money(20, 'USD')
        )
        self.trade = PriceList.objects.create(name='Trade')
        self.url = f'/dashboard/b2b/pricelists/{self.trade.pk}/'
        self.client.force_login(self.staff)

    def post(self, **data):
        return self.client.post(self.url, data, follow=True)

    def test_a_price_is_typed_for_a_sku(self):
        self.post(action='add_item', sku='AT-PB', price='12.50')
        row = PriceListItem.objects.get()
        self.assertEqual((row.product, row.variant), (self.book, self.paper))
        self.assertEqual(row.price, Money(Decimal('12.50'), 'USD'))

    @override_settings(STORE_CURRENCY='EUR')
    def test_a_price_is_in_the_products_currency(self):
        self.book.price = Money(20, 'EUR')
        self.book.save()
        self.post(action='add_item', sku='AT', price='12')
        self.assertEqual(str(PriceListItem.objects.get().price.currency), 'EUR')

    def test_a_second_price_replaces_the_first(self):
        self.post(action='add_item', sku='AT', price='12')
        self.post(action='add_item', sku='AT', price='11')
        self.assertEqual(PriceListItem.objects.get().price, Money(11, 'USD'))

    def test_a_zero_price_and_an_unknown_sku_are_refused(self):
        for data in (
            {'sku': 'AT', 'price': '0'},
            {'sku': 'AT', 'price': 'NaN'},
            {'sku': 'NOPE', 'price': '5'},
        ):
            with self.subTest(data=data):
                self.post(action='add_item', **data)
                self.assertFalse(PriceListItem.objects.exists())

    def test_a_company_is_linked_with_its_people(self):
        page = self.post(
            action='add_company', company='Acme', emails='BUYER@acme.example, nobody@acme.example'
        )
        account = Account.objects.get()
        self.assertEqual(list(account.customers.all()), [self.person])
        self.assertEqual(list(self.trade.accounts.all()), [account])
        self.assertContains(page, 'nobody@acme.example')
        self.assertContains(page, 'Acme')

    def test_linking_again_adds_people_and_no_second_company(self):
        self.post(action='add_company', company='Acme', emails='')
        self.post(action='add_company', company='acme', emails='buyer@acme.example')
        self.assertEqual(Account.objects.get().customers.count(), 1)

    def test_a_company_is_taken_off(self):
        account = Account.objects.create(name='Acme')
        self.trade.accounts.add(account)
        self.post(action='remove_company', account_id=str(account.pk))
        self.assertFalse(self.trade.accounts.exists())
        self.assertTrue(Account.objects.filter(pk=account.pk).exists())

    def test_the_page_says_when_lists_are_switched_off(self):
        self.assertContains(self.client.get(self.url), 'Price lists are switched off')

    def test_linda_reads_and_writes_the_same_lists(self):
        agent_tools.set_price_tool.handler(price_list='trade', sku='AT-PB', price='12.50')
        agent_tools.set_company_tool.handler(
            price_list='Trade', company='Acme', emails=['buyer@acme.example']
        )
        out = agent_tools.price_lists_tool.handler(name='Trade').output['price_lists'][0]
        self.assertEqual(out['companies'], [{'name': 'Acme', 'people': ['buyer@acme.example']}])
        self.assertEqual(out['prices'][0]['sku'], 'AT-PB')
        agent_tools.set_company_tool.handler(price_list='Trade', company='Acme', linked=False)
        self.assertFalse(self.trade.accounts.exists())
        with self.assertRaises(ToolError):
            agent_tools.set_price_tool.handler(price_list='Trade', sku='AT', price='0')

    def test_lindas_price_obeys_the_merchants_cap(self):
        from plugins.registry import app_registry

        core = app_registry.get('agent_core')
        core.set_config('max_price_change_pct', 10)
        self.addCleanup(core.invalidate_config_cache)
        with self.assertRaises(ToolError):
            agent_tools.set_price_tool.handler(price_list='Trade', sku='AT', price='5')

    def test_writes_ask_for_approval(self):
        self.assertTrue(agent_tools.set_price_tool.requires_approval)
        self.assertTrue(agent_tools.set_company_tool.requires_approval)
