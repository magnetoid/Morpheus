"""Where a product may be sold: the one seam (`core/sale_countries.py`, v0.205.0).

An app answers PRODUCT_SALE_COUNTRIES with a SaleRule (the book app does, for a book's
public-domain countries); everything that sells asks `check_line`, never the app.
"""

from __future__ import annotations

from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase

from core import sale_countries as sc
from core.hooks import MorpheusEvents, hook_registry

EVENT = MorpheusEvents.PRODUCT_SALE_COUNTRIES


class _Answering(SimpleTestCase):
    """Puts one handler on the event and gives the event's handlers back afterwards."""

    answer = None

    def setUp(self):
        saved = list(hook_registry._handlers.get(EVENT, []))
        self.addCleanup(lambda: hook_registry._handlers.__setitem__(EVENT, saved))
        hook_registry._handlers[EVENT] = []
        answer = self.answer

        def handler(value, product_id=None, **_):
            return answer if product_id == 'p1' else value

        hook_registry.register(EVENT, handler)

    def product(self, name='Styles'):
        return SimpleNamespace(pk='p1', name=name)


class NoRuleTests(_Answering):
    def test_no_answer_is_no_rule(self):
        self.assertIsNone(sc.rule_for('p2'))
        self.assertTrue(sc.sold_in(None, 'DE'))


class MalformedAnswerTests(_Answering):
    answer = {'rule': 'only'}

    def test_malformed_answer_is_no_rule(self):
        self.assertIsNone(sc.rule_for('p1'))


class OnlyUsTests(_Answering):
    answer = sc.SaleRule('only', frozenset({'US'}))

    def test_rule_for_reads_the_answer(self):
        self.assertEqual(sc.rule_for('p1'), self.answer)

    def test_only_and_except(self):
        self.assertFalse(sc.sold_in(sc.SaleRule('only', frozenset({'US'})), 'DE'))
        self.assertTrue(sc.sold_in(sc.SaleRule('only', frozenset({'US'})), 'US'))
        self.assertTrue(sc.sold_in(sc.SaleRule('except', frozenset({'DE'})), 'US'))
        self.assertFalse(sc.sold_in(sc.SaleRule('except', frozenset({'DE'})), 'DE'))
        self.assertTrue(sc.sold_in(sc.SaleRule('everywhere', frozenset()), 'DE'))

    def test_no_country_is_not_a_refusal(self):
        self.assertTrue(sc.sold_in(self.answer, ''))

    def test_download_checks_stated_and_connection(self):
        with self.assertRaises(sc.NotSoldInCountry) as caught:
            sc.check_line(product=self.product(), ships=False, stated_country='US', connection='DE')
        self.assertEqual(caught.exception.country, 'DE')
        self.assertIn('Styles', str(caught.exception))
        self.assertIn('Germany', str(caught.exception))

    def test_download_with_both_allowed_passes(self):
        sc.check_line(product=self.product(), ships=False, stated_country='US', connection='US')

    def test_download_address_beats_stated(self):
        with self.assertRaises(sc.NotSoldInCountry):
            sc.check_line(
                product=self.product(), ships=False, address_country='DE', stated_country='US'
            )

    def test_shipping_line_ignores_connection(self):
        sc.check_line(product=self.product(), ships=True, address_country='US', connection='DE')

    def test_shipping_line_to_a_refused_country(self):
        with self.assertRaises(sc.NotSoldInCountry):
            sc.check_line(product=self.product(), ships=True, address_country='GB')

    def test_require_country_without_one(self):
        with self.assertRaises(sc.CountryNeeded) as caught:
            sc.check_line(product=self.product(), ships=False, require_country=True)
        self.assertIn('Styles', str(caught.exception))
        # A connection country is not the buyer's own: still needed.
        with self.assertRaises(sc.CountryNeeded):
            sc.check_line(
                product=self.product(), ships=False, connection='US', require_country=True
            )
        sc.check_line(product=self.product(), ships=False)  # no raise without the flag

    def test_unrestricted_product_never_raises(self):
        other = SimpleNamespace(pk='p2', name='Other')
        sc.check_line(product=other, ships=False, connection='DE', require_country=True)


class OnlyNowhereTests(_Answering):
    answer = sc.SaleRule('only', frozenset())

    def test_only_with_no_countries_sells_nowhere(self):
        self.assertFalse(sc.sold_in(self.answer, 'US'))
        with self.assertRaises(sc.NotSoldInCountry):
            sc.check_line(product=self.product(), ships=True, address_country='US')


class ConnectionCountryTests(SimpleTestCase):
    def setUp(self):
        self.rf = RequestFactory()

    def test_connection_country_ignores_unknown_and_tor(self):
        self.assertEqual(sc.connection_country(None), '')
        self.assertEqual(sc.connection_country(self.rf.get('/')), '')
        for code in ('XX', 'T1', 'xx'):
            self.assertEqual(sc.connection_country(self.rf.get('/', HTTP_CF_IPCOUNTRY=code)), '')
        self.assertEqual(sc.connection_country(self.rf.get('/', HTTP_CF_IPCOUNTRY='de')), 'DE')

    def test_a_verified_api_client_has_no_connection_country(self):
        for attr, value in (
            ('_morph_token_valid', True),
            ('_morpheus_api_key', object()),
            ('agent_capabilities', {'is_agent': True}),
        ):
            request = self.rf.get('/', HTTP_CF_IPCOUNTRY='DE', HTTP_AUTHORIZATION='Bearer abc')
            setattr(request, attr, value)
            self.assertEqual(sc.connection_country(request), '', attr)

    def test_a_made_up_token_changes_nothing(self):
        request = self.rf.get('/', HTTP_CF_IPCOUNTRY='DE', HTTP_AUTHORIZATION='Bearer abc')
        request._morph_token_valid = False
        self.assertEqual(sc.connection_country(request), 'DE')

    def test_country_name(self):
        self.assertEqual(sc.country_name('DE'), 'Germany')
        self.assertEqual(sc.country_name('ZZ'), 'ZZ')
