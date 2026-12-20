"""A visitor asks for a quote; the request lands as a draft quote, a lead and two
emails, and fires QUOTE_REQUESTED once (v0.228.0)."""

from __future__ import annotations

from unittest import mock

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from djmoney.money import Money

from core.hooks import MorpheusEvents, hook_registry
from plugins.installed.b2b.models import Quote
from plugins.installed.catalog.models import Product
from plugins.installed.crm.models import Lead
from plugins.installed.quote_requests.models import QuoteRequest
from plugins.installed.quote_requests.selling import mark
from plugins.registry import app_registry

URL = '/quote-request/'


def answers(product, **changes):
    data = {
        'product_id': str(product.pk),
        'name': 'Ana Petrović',
        'email': 'ana@example.com',
        'phone': '+382 67 000 000',
        'use': 'clinic',
        'country': 'ME',
        'quantity': '2',
        'message': 'For our recovery centre.',
    }
    data.update(changes)
    return data


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class RequestFormTests(TestCase):
    def setUp(self):
        cache.clear()
        self.chamber = Product.objects.create(
            name='Oxy chamber', slug='oxy-chamber', sku='OXY', status='active',
            price=Money(0, 'USD'),
        )  # fmt: skip
        mark(self.chamber, True)
        self.events = []
        event = MorpheusEvents.QUOTE_REQUESTED
        saved = list(hook_registry._handlers.get(event, []))
        self.addCleanup(hook_registry._handlers.__setitem__, event, saved)
        hook_registry.register(event, lambda **kw: self.events.append(kw))

        patcher = mock.patch('core.utils.site.store_contact_email', return_value='shop@example.com')
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, data):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(URL, data)

    def test_a_request_makes_its_quote_lead_emails_and_event(self):
        response = self.post(answers(self.chamber))
        self.assertEqual(response.status_code, 302)
        req = QuoteRequest.objects.get()
        self.assertEqual(
            (req.name, req.use, req.country, req.quantity), ('Ana Petrović', 'clinic', 'ME', 2)
        )
        self.assertEqual(req.product, self.chamber)
        quote = req.quote
        self.assertEqual(quote.state, 'draft')
        self.assertEqual(quote.contact_email, 'ana@example.com')
        self.assertEqual(quote.destination['country'], 'ME')
        line = quote.lines.get()
        self.assertEqual(
            (line.product, line.quantity, line.unit_price.amount), (self.chamber, 2, 0)
        )
        self.assertTrue(Lead.objects.filter(email='ana@example.com').exists())
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0]['kind'], 'quote')
        self.assertEqual(self.events[0]['reference'], str(req.pk))

    def test_a_product_with_no_sku_gets_a_described_line(self):
        self.chamber.sku = ''
        self.chamber.save()
        self.post(answers(self.chamber))
        line = QuoteRequest.objects.get().quote.lines.get()
        self.assertIn('Oxy chamber', line.description)

    def test_bad_answers_save_nothing(self):
        for bad in ({'email': 'nope'}, {'country': 'XX'}, {'quantity': '0'}, {'quantity': '51'},
                    {'use': 'other'}, {'name': ''}):  # fmt: skip
            with self.subTest(bad=bad):
                cache.clear()
                response = self.post(answers(self.chamber, **bad))
                self.assertEqual(response.status_code, 400)
        self.assertFalse(QuoteRequest.objects.exists())
        self.assertFalse(Quote.objects.exists())

    def test_a_product_not_sold_by_quote_is_refused(self):
        mug = Product.objects.create(
            name='Mug', slug='mug', sku='MUG', status='active', price=Money(8, 'USD')
        )
        self.assertEqual(self.post(answers(mug)).status_code, 404)

    def test_the_bot_check_refusal_saves_nothing(self):
        event = MorpheusEvents.BOT_CHECK_PASSES
        saved = list(hook_registry._handlers.get(event, []))
        self.addCleanup(hook_registry._handlers.__setitem__, event, saved)
        hook_registry.register(
            event, lambda value, form='', **kw: False if form == 'quote' else value
        )
        self.assertEqual(self.post(answers(self.chamber)).status_code, 400)
        self.assertFalse(QuoteRequest.objects.exists())

    def test_one_address_is_limited(self):
        for _ in range(5):
            self.assertEqual(self.post(answers(self.chamber)).status_code, 302)
        self.assertEqual(self.post(answers(self.chamber)).status_code, 429)
        self.assertEqual(QuoteRequest.objects.count(), 5)

    def test_the_form_is_on_the_page_only_when_sold_by_quote(self):
        html = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('id="quote-request"', html)
        mark(self.chamber, False)
        html = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertNotIn('id="quote-request"', html)

    def test_switched_off_there_is_no_form_and_no_door(self):
        app_registry._active.discard('quote_requests')
        self.addCleanup(app_registry._active.add, 'quote_requests')
        self.assertNotIn(
            'id="quote-request"', self.client.get('/products/oxy-chamber/').content.decode()
        )
        self.assertEqual(self.post(answers(self.chamber)).status_code, 404)

    def test_analytics_counts_a_lead(self):
        from plugins.installed.analytics.models import AnalyticsEvent

        self.post(answers(self.chamber))
        self.assertTrue(AnalyticsEvent.objects.filter(kind='lead', name='quote.requested').exists())

    def test_a_variable_product_gets_a_described_line(self):
        from plugins.installed.catalog.models import ProductVariant

        self.chamber.product_type = 'variable'
        self.chamber.save()
        ProductVariant.objects.create(
            product=self.chamber, name='Two seats', sku='OXY-2', price=Money(0, 'USD')
        )
        self.assertEqual(self.post(answers(self.chamber)).status_code, 302)
        line = QuoteRequest.objects.get().quote.lines.get()
        self.assertIn('Oxy chamber', line.description)
