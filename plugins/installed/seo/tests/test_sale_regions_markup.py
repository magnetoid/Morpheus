"""An offer names the countries its product may be sold in (v0.205.0).

The rule comes from core/sale_countries.py (the book app answers it); a product with
no rule publishes what it did before.
"""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from core.hooks import MorpheusEvents, hook_registry
from core.sale_countries import SaleRule
from plugins.installed.catalog.models import Product
from plugins.installed.seo.services.jsonld import book_jsonld, product_jsonld

EVENT = MorpheusEvents.PRODUCT_SALE_COUNTRIES
BOOK = {
    'name': 'Styles',
    'path': '/products/styles/',
    'authors': ['Agatha Christie'],
    'price': '9.00',
    'currency': 'USD',
}


def _offer(book: dict) -> dict:
    return book['workExample']['potentialAction']['expectsAcceptanceOf']


class BookOfferRegionTests(TestCase):
    def test_book_offer_regions(self):
        only = _offer(book_jsonld({**BOOK, 'sale_rule': 'only', 'sale_countries': ['US', 'CA']}))
        self.assertEqual(
            only['eligibleRegion'],
            [{'@type': 'Country', 'name': 'CA'}, {'@type': 'Country', 'name': 'US'}],
        )
        self.assertNotIn('ineligibleRegion', only)

        excluded = _offer(book_jsonld({**BOOK, 'sale_rule': 'except', 'sale_countries': ['DE']}))
        self.assertEqual(excluded['ineligibleRegion'], [{'@type': 'Country', 'name': 'DE'}])
        self.assertEqual(excluded['eligibleRegion'], _offer(book_jsonld(BOOK))['eligibleRegion'])

        plain = _offer(book_jsonld(BOOK))
        self.assertIsInstance(plain['eligibleRegion'], dict)
        self.assertNotIn('ineligibleRegion', plain)

    def test_an_excluded_default_region_is_not_claimed(self):
        offer = _offer(book_jsonld({**BOOK, 'sale_rule': 'except', 'sale_countries': ['US']}))
        self.assertEqual(offer['ineligibleRegion'], [{'@type': 'Country', 'name': 'US'}])
        self.assertNotIn('eligibleRegion', offer)

    def test_nowhere_claims_no_region(self):
        offer = _offer(book_jsonld({**BOOK, 'sale_rule': 'only', 'sale_countries': []}))
        self.assertNotIn('eligibleRegion', offer)


class ProductOfferRegionTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Styles', slug='styles', sku='STY', status='active',
            price=Money(Decimal('9.00'), 'USD'),
        )  # fmt: skip
        saved = list(hook_registry._handlers.get(EVENT, []))
        self.addCleanup(lambda: hook_registry._handlers.__setitem__(EVENT, saved))
        hook_registry._handlers[EVENT] = []
        self.rule = None
        pid = str(self.product.pk)
        hook_registry.register(
            EVENT, lambda value, product_id=None, **_: self.rule if product_id == pid else value
        )

    def offers(self):
        return product_jsonld(self.product, base_url='https://shop.test/')['offers']

    def test_product_offer_regions(self):
        self.assertNotIn('eligibleRegion', self.offers())
        self.rule = SaleRule('only', frozenset({'US'}))
        self.assertEqual(self.offers()['eligibleRegion'], [{'@type': 'Country', 'name': 'US'}])
        self.rule = SaleRule('except', frozenset({'DE', 'FR'}))
        offers = self.offers()
        self.assertEqual(
            offers['ineligibleRegion'],
            [{'@type': 'Country', 'name': 'DE'}, {'@type': 'Country', 'name': 'FR'}],
        )
        self.assertNotIn('eligibleRegion', offers)

    def test_product_dict_uses_its_id(self):
        self.rule = SaleRule('only', frozenset({'US'}))
        data = {
            'id': str(self.product.pk), 'name': 'Styles', 'slug': 'styles',
            'price': {'amount': '9.00', 'currency': 'USD'},
        }  # fmt: skip
        out = product_jsonld(data, base_url='https://shop.test/', model=self.product)
        self.assertEqual(out['offers']['eligibleRegion'], [{'@type': 'Country', 'name': 'US'}])
