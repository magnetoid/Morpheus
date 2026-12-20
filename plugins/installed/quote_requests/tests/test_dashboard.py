"""Quote requests in the dashboard, the product editor's card and Linda's tools (v0.228.0)."""

from __future__ import annotations

from django.test import TestCase
from djmoney.money import Money

from core.quote_only import by_quote
from plugins.installed.catalog.models import Product
from plugins.installed.customers.models import Customer
from plugins.installed.quote_requests import agent_tools, services
from plugins.installed.quote_requests.models import QuoteRequest
from plugins.installed.quote_requests.selling import mark

BACKEND = 'django.contrib.auth.backends.ModelBackend'
LIST = '/dashboard/apps/quote_requests/requests/'


class Case(TestCase):
    def setUp(self):
        self.chamber = Product.objects.create(
            name='Oxy chamber', slug='oxy-chamber', sku='OXY', status='active',
            price=Money(0, 'USD'),
        )  # fmt: skip
        mark(self.chamber, True)
        with self.captureOnCommitCallbacks(execute=False):
            self.req = services.request_quote(
                product=self.chamber,
                answers={
                    'name': 'Ana Petrović', 'email': 'ana@example.com', 'phone': '',
                    'use': 'clinic', 'country': 'ME', 'quantity': 2, 'message': 'Recovery centre',
                },
            )  # fmt: skip
        self.staff = Customer.objects.create_superuser(
            email='owner@shop.example', username='owner', password='x'
        )


class DashboardTests(Case):
    def test_only_staff(self):
        detail = f'/dashboard/quote-requests/{self.req.pk}/'
        for url in (LIST, detail):
            with self.subTest(url=url):
                self.assertNotEqual(self.client.get(url).status_code, 200)
        buyer = Customer.objects.create_user(email='b@example.com', username='b', password='x')
        self.client.force_login(buyer, backend=BACKEND)
        self.assertNotEqual(self.client.get(detail).status_code, 200)
        self.client.post(f'{detail}close/')
        self.assertEqual(QuoteRequest.objects.get().state, 'new')

    def test_the_list_and_a_request(self):
        self.client.force_login(self.staff, backend=BACKEND)
        html = self.client.get(LIST).content.decode()
        for text in ('Ana Petrović', 'Oxy chamber', 'Montenegro', 'A clinic, gym or spa'):
            self.assertIn(text, html)
        detail = self.client.get(f'/dashboard/quote-requests/{self.req.pk}/').content.decode()
        self.assertIn(f'/dashboard/b2b/quotes/{self.req.quote_id}/', detail)
        self.assertIn('Recovery centre', detail)
        self.assertIn('Send quotes', detail)  # b2b quotes are off: the page says so

    def test_close(self):
        self.client.force_login(self.staff, backend=BACKEND)
        response = self.client.post(f'/dashboard/quote-requests/{self.req.pk}/close/')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(QuoteRequest.objects.get().state, 'closed')

    def test_the_product_card_marks_and_unmarks(self):
        from core.hooks import MorpheusEvents, hook_registry

        cards = hook_registry.filter(MorpheusEvents.PRODUCT_FORM_CARDS, [], product=self.chamber)
        self.assertTrue(
            any(c['template'] == 'quote_requests/_product_form_card.html' for c in cards)
        )
        hook_registry.fire(
            MorpheusEvents.PRODUCT_FORM_SAVED, product=self.chamber, post={'quote_card': '1'}
        )
        self.assertFalse(by_quote(self.chamber))
        hook_registry.fire(
            MorpheusEvents.PRODUCT_FORM_SAVED,
            product=self.chamber,
            post={'quote_card': '1', 'sold_by_quote': 'on'},
        )
        self.assertTrue(by_quote(self.chamber))
        hook_registry.fire(MorpheusEvents.PRODUCT_FORM_SAVED, product=self.chamber, post={})
        self.assertTrue(by_quote(self.chamber))  # the card was not on this form

    def test_search_finds_a_request(self):
        from core.hooks import MorpheusEvents, hook_registry

        rows = hook_registry.filter(
            MorpheusEvents.DASHBOARD_SEARCH, [], query='ana@example.com', words=['ana@example.com']
        )
        self.assertTrue(any('Ana Petrović' in str(r) for r in rows))


class ToolTests(Case):
    def test_list(self):
        out = agent_tools.list_tool.invoke({}).output
        self.assertEqual(out['requests'][0]['email'], 'ana@example.com')
        self.assertEqual(out['requests'][0]['quote_number'], self.req.quote.quote_number)

    def test_close(self):
        agent_tools.close_tool.invoke({'id': str(self.req.pk)})
        self.assertEqual(QuoteRequest.objects.get().state, 'closed')

    def test_mark(self):
        mug = Product.objects.create(
            name='Mug', slug='mug', sku='MUG', status='active', price=Money(8, 'USD')
        )
        agent_tools.mark_tool.invoke({'slug': 'mug', 'sold_by_quote': True})
        self.assertTrue(by_quote(mug))
        self.assertTrue(agent_tools.mark_tool.requires_approval is False)
