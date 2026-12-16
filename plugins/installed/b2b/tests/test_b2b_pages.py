"""The quote and company pages, the order panel and Linda's tools (R6, v0.223.0)."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from core.agents import ToolError
from plugins.installed.b2b import agent_tools, companies, net_terms
from plugins.installed.b2b.models import NetTermsAgreement, Quote
from plugins.installed.b2b.tests.test_quotes import switch
from plugins.installed.catalog.models import Product
from plugins.installed.crm.models import Account
from plugins.installed.customers.models import Customer
from plugins.installed.orders.models import Order

BACKEND = 'django.contrib.auth.backends.ModelBackend'


class PagesCase(TestCase):
    def setUp(self):
        switch(self, quotes_enabled=True, net_terms_enabled=True)
        self.staff = Customer.objects.create_superuser(
            email='owner@shop.example', username='owner', password='x'
        )
        self.buyer = Customer.objects.create_user(
            email='ana@acme.example', username='ana', password='x'
        )
        Product.objects.create(
            name='Atlas', slug='atlas', sku='AT', status='active', price=Money(20, 'USD')
        )
        self.client.force_login(self.staff, backend=BACKEND)


class DashboardTests(PagesCase):
    def test_only_staff(self):
        quote = Quote.objects.create()
        company = Account.objects.create(name='Acme')
        pages = (
            '/dashboard/apps/b2b/quotes/',
            '/dashboard/apps/b2b/companies/',
            f'/dashboard/b2b/quotes/{quote.pk}/',
            f'/dashboard/b2b/companies/{company.pk}/',
        )
        for page in pages:
            self.assertEqual(self.client.get(page).status_code, 200, page)
        self.client.force_login(self.buyer, backend=BACKEND)
        for page in pages:
            self.assertNotEqual(self.client.get(page).status_code, 200, page)
            self.client.post(page, {'company': 'Evil', 'action': 'send'})
        self.assertFalse(Account.objects.filter(name='Evil').exists())

    def test_a_quote_from_start_to_sent(self):
        made = self.client.post(
            '/dashboard/apps/b2b/quotes/', {'email': 'ana@acme.example', 'company': 'Acme'}
        )
        page = made['Location']
        self.client.post(page, {'action': 'add_line', 'sku': 'AT', 'quantity': '3'})
        details = {'email': 'ana@acme.example', 'company': 'Acme', 'country': 'DE'}
        self.client.post(page, {'action': 'details', **details, 'valid_until': '2099-01-31'})
        shown = self.client.get(page)
        self.assertContains(shown, 'value="2099-01-31"')
        self.assertContains(shown, '<option value="DE" selected>')
        self.client.post(page, {'action': 'send'})
        quote = Quote.objects.get()
        self.assertEqual((quote.state, quote.total.amount), ('sent', Decimal('60.00')))
        self.assertContains(self.client.get(page), quote.token)
        self.client.post(page, {'action': 'reopen'})
        line = quote.lines.get()
        for wrong in ('', 'nonsense'):
            self.client.post(page, {'action': 'remove_line', 'line_id': wrong})
        self.assertTrue(quote.lines.exists())
        self.client.post(page, {'action': 'remove_line', 'line_id': str(line.pk)})
        self.assertFalse(quote.lines.exists())

    def test_a_company_its_buyers_and_its_terms(self):
        made = self.client.post(
            '/dashboard/apps/b2b/companies/',
            {'company': 'Acme', 'emails': 'ana@acme.example nobody@acme.example'},
        )
        page = made['Location']
        shown = self.client.get(page)
        self.assertContains(shown, 'Email not confirmed')
        self.assertContains(shown, 'nobody@acme.example')
        terms = {'action': 'terms', 'net_days': '45', 'credit_limit': '500', 'is_active': 'on'}
        self.client.post(page, terms)
        agreement = NetTermsAgreement.objects.get()
        self.assertEqual((agreement.net_days, agreement.credit_limit.amount), (45, 500))
        self.client.post(page, {**terms, 'net_days': '7'})
        self.client.post(page, {**terms, 'credit_limit': '-5'})
        agreement.refresh_from_db()
        self.assertEqual((agreement.net_days, agreement.credit_limit.amount), (45, 500))
        # An empty limit is no limit; 0 is a limit of nothing.
        self.client.post(page, {**terms, 'credit_limit': '0'})
        agreement.refresh_from_db()
        self.assertEqual(agreement.credit_limit.amount, 0)
        self.assertContains(self.client.get(page), 'value="0.00"')
        self.client.post(page, {**terms, 'credit_limit': ''})
        agreement.refresh_from_db()
        self.assertIsNone(agreement.credit_limit)
        self.client.post(page, {'action': 'remove_person', 'email': 'ana@acme.example'})
        self.assertFalse(Account.objects.get().customers.exists())

    def test_the_order_page_says_what_is_owed(self):
        company, _ = companies.save_company('Acme', ['ana@acme.example'])
        order = Order.objects.create(
            customer=self.buyer,
            subtotal=Money(10, 'USD'),
            total=Money(10, 'USD'),
            payment_gateway='net_terms',
            metadata={
                net_terms.KEY: {
                    'account': str(company.pk),
                    'company': 'Acme',
                    'days': 30,
                    'due': '2020-01-01',
                }
            },
        )
        page = self.client.get(f'/dashboard/orders/{order.order_number}/')
        self.assertContains(page, 'Overdue')
        self.assertContains(
            self.client.get(f'/dashboard/b2b/companies/{company.pk}/'), order.order_number
        )


class ToolTests(PagesCase):
    def test_linda_writes_and_sends_a_quote(self):
        saved = agent_tools.save_quote_tool.invoke(
            {
                'email': 'ana@acme.example',
                'company': 'Acme',
                'country': 'DE',
                'discount': '5',
                'lines': [{'sku': 'AT', 'quantity': 2}, {'description': 'Wrap', 'price': '3'}],
            }
        ).output
        self.assertEqual(saved['total'], str(Money('38.00', 'USD')))
        number = saved['quote_number']
        again = agent_tools.save_quote_tool.invoke(
            {'quote_number': number, 'lines': [{'sku': 'AT'}]}
        ).output
        self.assertEqual(Quote.objects.count(), 1)
        self.assertEqual(Quote.objects.get().lines.count(), 1)
        self.assertEqual(again['state'], 'draft')
        self.assertTrue(agent_tools.send_quote_tool.requires_approval)
        agent_tools.send_quote_tool.invoke({'quote_number': number})
        self.assertEqual(Quote.objects.get().state, 'sent')
        with self.assertRaises(ToolError):
            agent_tools.save_quote_tool.invoke({'quote_number': number, 'note': 'x'})

    def test_a_refused_line_leaves_the_quote_as_it_was(self):
        saved = agent_tools.save_quote_tool.invoke({'lines': [{'sku': 'AT'}]}).output
        with self.assertRaises(ToolError):
            agent_tools.save_quote_tool.invoke(
                {'quote_number': saved['quote_number'], 'lines': [{'sku': 'NOPE'}]}
            )
        self.assertEqual(Quote.objects.get().lines.count(), 1)

    def test_linda_sets_terms_and_reads_companies(self):
        agent_tools.set_company_tool.invoke({'company': 'Acme', 'emails': ['ana@acme.example']})
        with self.assertRaises(ToolError):  # no limit must be said, never assumed
            agent_tools.set_net_terms_tool.invoke({'account_name': 'Acme', 'net_days': 30})
        agent_tools.set_net_terms_tool.invoke(
            {'account_name': 'Acme', 'net_days': 30, 'credit_limit': '250'}
        )
        agent_tools.set_net_terms_tool.invoke({'account_name': 'Acme', 'net_days': 60})
        row = agent_tools.companies_tool.invoke({}).output['companies'][0]
        self.assertEqual(row['terms'], {'net_days': 60, 'credit_limit': '250.00', 'active': True})
        agent_tools.set_company_tool.invoke(
            {'company': 'Acme', 'remove_emails': ['ana@acme.example']}
        )
        self.assertEqual(agent_tools.companies_tool.invoke({}).output['companies'][0]['people'], [])
