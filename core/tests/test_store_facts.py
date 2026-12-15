"""Store facts for agents (v0.218.0): one list, filled by the app that owns each fact.

An assistant asked "does this shop take returns?" or "do they ship to Croatia?" had
to guess from product pages. ``core.store_facts.collect()`` fires STORE_FACTS; each
owner adds what its settings say, and adds nothing while its source is empty, so a
store never publishes a default as its policy. llms.txt, agents.md and Linda's
``store.facts`` read the same list.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest import mock

from django.test import TestCase
from djmoney.money import Money

from core import store_facts
from plugins.registry import app_registry
from plugins.testing import set_app_settings


def _facts() -> dict:
    return {f['key']: f for f in store_facts.collect()}


def _goods():
    from plugins.installed.catalog.models import Product

    return Product.objects.create(
        name='Atlas', slug='atlas', price=Money(10, 'EUR'), status='active', requires_shipping=True
    )


class CoreFactTests(TestCase):
    def test_a_fact_is_key_label_value(self):
        for fact in store_facts.collect():
            self.assertEqual(set(fact), {'key', 'label', 'value'})
            self.assertTrue(all(isinstance(fact[k], str) and fact[k] for k in fact))

    def test_the_contact_email_only_when_set_and_never_the_phone(self):
        from core.models import StoreSettings

        self.assertNotIn('contact_email', _facts())
        row = StoreSettings.objects.first() or StoreSettings.objects.create()
        row.contact_email = 'help@example.test'
        row.support_phone = '+385 1 234 5678'
        row.save()
        facts = _facts()
        self.assertEqual(facts['contact_email']['value'], 'help@example.test')
        self.assertNotIn('+385 1 234 5678', [f['value'] for f in facts.values()])


class CurrencyFactTests(TestCase):
    """The currency is what the products are priced in: the settings column
    defaults to USD, and a euro store published "Prices in: USD" (v0.218.1)."""

    def test_the_settings_default_is_never_published(self):
        from core.models import StoreSettings

        StoreSettings.objects.first() or StoreSettings.objects.create()
        self.assertNotIn('currency', _facts())

    def test_what_the_products_are_priced_in(self):
        _goods()
        self.assertEqual(_facts()['currency']['value'], 'EUR')

    def test_a_variable_product_counts_at_its_variants_price(self):
        from plugins.installed.catalog.models import Product, ProductVariant

        book = Product.objects.create(
            name='Novel',
            slug='novel',
            price=Money(0, 'USD'),
            status='active',
            product_type='variable',
        )
        ProductVariant.objects.create(
            product=book, name='Paperback', sku='NOVEL-P', price=Money(12, 'EUR')
        )
        self.assertEqual(_facts()['currency']['value'], 'EUR')

    def test_a_store_of_services_states_it_too(self):
        from plugins.installed.catalog.models import Product

        Product.objects.create(
            name='Kayak trip',
            slug='kayak-trip',
            price=Money(45, 'EUR'),
            status='active',
            product_type='service',
        )
        self.assertEqual(_facts()['currency']['value'], 'EUR')


class ReturnsFactTests(TestCase):
    def test_nothing_while_the_store_ships_nothing(self):
        self.assertNotIn('returns', _facts())

    def test_the_window_the_merchant_set(self):
        _goods()
        self.assertIn('30 days', _facts()['returns']['value'])
        set_app_settings(self, 'returns_portal', return_window_days=14, return_fees='free')
        value = _facts()['returns']['value']
        self.assertIn('14 days', value)
        self.assertIn('free', value.lower())

    def test_no_returns_is_said_plainly(self):
        _goods()
        set_app_settings(self, 'returns_portal', return_window_days=0)
        self.assertEqual(_facts()['returns']['value'], 'Not accepted')

    def test_a_switched_off_app_says_nothing(self):
        _goods()
        app_registry._active.discard('returns_portal')
        self.addCleanup(app_registry._active.add, 'returns_portal')
        self.assertNotIn('returns', _facts())


class ShippingFactTests(TestCase):
    def _zone(self, countries, lo=None, hi=None):
        from plugins.installed.shipping.models import ShippingRate, ShippingZone

        zone = ShippingZone.objects.create(name='Zone', countries=countries)
        ShippingRate.objects.create(
            zone=zone,
            name='Standard',
            computation='flat',
            estimated_days_min=lo,
            estimated_days_max=hi,
        )
        return zone

    def test_nothing_without_a_rate(self):
        _goods()
        self.assertNotIn('ships_to', _facts())

    def test_destinations_and_days(self):
        _goods()
        self._zone(['HR', 'SI'], 2, 4)
        facts = _facts()
        self.assertEqual(facts['ships_to']['value'], 'HR, SI')
        self.assertEqual(facts['delivery_days']['value'], '2–4 days')

    def test_a_switched_off_rate_is_not_published(self):
        from plugins.installed.shipping.models import ShippingRate

        _goods()
        self._zone(['HR'], 2, 3)
        self._zone(['*'], 1, 1)
        ShippingRate.objects.filter(zone__countries=['*']).update(is_active=False)
        facts = _facts()
        self.assertEqual(facts['ships_to']['value'], 'HR')
        self.assertEqual(facts['delivery_days']['value'], '2–3 days')

    def test_everywhere(self):
        _goods()
        self._zone(['*'])
        facts = _facts()
        self.assertEqual(facts['ships_to']['value'], 'Worldwide')
        self.assertNotIn('delivery_days', facts)


class PaymentFactTests(TestCase):
    def test_the_methods_a_shopper_is_offered(self):
        methods = [SimpleNamespace(label='Card'), SimpleNamespace(label='Bank transfer')]
        with mock.patch(
            'plugins.installed.payments.gateway.gateway_registry.enabled_gateways',
            return_value=methods,
        ):
            self.assertEqual(_facts()['payment_methods']['value'], 'Card, Bank transfer')

    def test_paid_on_delivery_is_left_out_when_nothing_ships(self):
        calls = []

        def offered(**kwargs):
            calls.append(kwargs)
            return [SimpleNamespace(label='Card')]

        with mock.patch(
            'plugins.installed.payments.gateway.gateway_registry.enabled_gateways',
            side_effect=offered,
        ):
            _facts()
            self.assertEqual(calls[-1], {'ships': False})
            _goods()
            _facts()
            self.assertEqual(calls[-1], {'ships': True})

    def test_none_when_nothing_is_offered(self):
        with mock.patch(
            'plugins.installed.payments.gateway.gateway_registry.enabled_gateways',
            return_value=[],
        ):
            self.assertNotIn('payment_methods', _facts())


class CheckoutFactTests(TestCase):
    def test_guest_checkout(self):
        self.assertEqual(_facts()['guest_checkout']['value'], 'Available')
        set_app_settings(self, 'orders', allow_guest_checkout=False)
        self.assertEqual(_facts()['guest_checkout']['value'], 'Sign-in required')


class PublishedFactTests(TestCase):
    def setUp(self):
        from core.models import StoreSettings

        row = StoreSettings.objects.first() or StoreSettings.objects.create()
        row.contact_email = 'help@example.test'
        row.save()

    def test_llms_txt_has_a_store_policies_section(self):
        from plugins.installed.seo.services.crawler_files import render_llms_txt

        text = render_llms_txt()
        self.assertIn('## Store policies', text)
        self.assertIn('- Contact email: help@example.test', text)

    def test_agents_md_has_them_too(self):
        from plugins.installed.seo.services.crawler_files import render_agents_md

        self.assertIn('- Contact email: help@example.test', render_agents_md())

    def test_linda_reads_the_same_list(self):
        from core.assistant.tools import admin_ops

        out = admin_ops.store_facts_tool.invoke({}).output
        self.assertIn(
            {'key': 'contact_email', 'label': 'Contact email', 'value': 'help@example.test'},
            out['facts'],
        )


class AcpManifestTests(TestCase):
    def test_no_payment_handler_while_payments_are_off(self):
        resp = self.client.get('/.well-known/acp.json')
        self.assertEqual(resp.json()['capabilities']['payment_handlers'], [])
        self.assertNotIn('completeCheckoutSession', resp.json()['checkout']['operations'])
