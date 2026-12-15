"""Every place a shopper reads a price shows the one they will be charged (R5)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.template import Context, Template
from django.test import RequestFactory, TestCase
from djmoney.money import Money

from api.client import internal_graphql
from morpheus.core import MorpheusEvents, hook_registry
from plugins.installed.catalog.models import Product, ProductVariant
from plugins.installed.customers.models import Customer

QUERY = """query($slug: String!) { product(slug: $slug) {
  price { amount } variants { price { amount } } agentMetadata { priceAmount } } }"""


class CustomerPriceShownTests(TestCase):
    def setUp(self):
        cache.clear()
        self.buyer = Customer.objects.create_user(
            email='buyer@example.com', username='buyer', password='x'
        )
        self.book = Product.objects.create(
            name='Quillfeather', slug='quillfeather', sku='QF', status='active', price=41
        )
        ProductVariant.objects.create(
            product=self.book, name='PB', sku='QF-PB', price=Money(Decimal('41'), 'USD')
        )

        def rule(value, customer=None, **kw):
            mine = customer is not None and getattr(customer, 'pk', None) == self.buyer.pk
            return Money(Decimal('33'), 'USD') if mine else value

        hook_registry.register(MorpheusEvents.PRODUCT_CALCULATE_PRICE, rule, priority=10)
        self.addCleanup(hook_registry.unregister, MorpheusEvents.PRODUCT_CALCULATE_PRICE, rule)

    def request(self, user):
        request = RequestFactory().get('/')
        request.user = user
        return request

    def prices(self, user):
        data = internal_graphql(QUERY, {'slug': 'quillfeather'}, request=self.request(user))
        product = data['product']
        return [
            Decimal(str(p))
            for p in (
                product['price']['amount'],
                product['variants'][0]['price']['amount'],
                product['agentMetadata']['priceAmount'],
            )
        ]

    def test_graphql_answers_the_customers_price(self):
        self.assertEqual(self.prices(self.buyer), [Decimal('33')] * 3)
        self.assertEqual(self.prices(AnonymousUser()), [Decimal('41')] * 3)

    def test_graphql_without_a_request_answers_the_public_price(self):
        data = internal_graphql(QUERY, {'slug': 'quillfeather'})
        self.assertEqual(Decimal(data['product']['price']['amount']), Decimal('41'))

    def test_quick_search_shows_the_customers_price(self):
        url = '/api/quick-search/?q=quillfeather'
        self.assertEqual(self.client.get(url).json()['results'][0]['price'], '$41.00')
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(url).json()['results'][0]['price'], '$33.00')

    def test_related_products_show_the_customers_price(self):
        from plugins.installed.storefront.views.home import _serialize_product

        shown = _serialize_product(self.book, customer=self.buyer)
        self.assertEqual(shown['price']['amount'], 33.0)

    def test_the_card_tag_shows_the_customers_price(self):
        tag = Template('{% load pricing %}{% storefront_price product as p %}{{ p.amount }}')
        shown = tag.render(Context({'product': self.book, 'request': self.request(self.buyer)}))
        self.assertEqual(Decimal(shown), Decimal('33'))


class CardsAskForTheShoppersPriceTests(TestCase):
    """A card that prints a product's own price column skips every price rule."""

    CARDS = (
        'themes/library/montenegro/templates/storefront/_product_card.html',
        'themes/library/montenegro/templates/storefront/vendor_detail.html',
        'themes/library/montenegro/templates/wishlist/wishlist.html',
        'themes/library/croatia/templates/storefront/_product_card.html',
        'themes/library/croatia/templates/storefront/vendor_detail.html',
        'themes/library/croatia/templates/wishlist/wishlist.html',
        'plugins/installed/advanced_ecommerce/templates/advanced_ecommerce/blocks/_recently_viewed_card.html',
        'plugins/installed/dynamics/templates/dynamics/_card.html',
        'plugins/installed/live_commerce/templates/live_commerce/event.html',
    )

    def test_no_card_prints_the_raw_price(self):
        for name in self.CARDS:
            text = (Path(settings.BASE_DIR) / name).read_text()
            with self.subTest(card=name):
                self.assertIn('{% storefront_price ', text)
                for raw in ('product.display_price', 'p.display_price', 'product.price|money'):
                    self.assertNotIn('{{ ' + raw, text)

    def test_a_cached_shelf_is_kept_per_customer(self):
        """One buyer's price must never be served to the next visitor from a cache."""
        shelves = 0
        for page in (Path(settings.BASE_DIR) / 'themes/library').glob(
            '*/templates/storefront/product_detail.html'
        ):
            for line in page.read_text().splitlines():
                if '{% cache ' in line and 'pdp_related' in line:
                    shelves += 1
                    with self.subTest(theme=page.parts[-4]):
                        self.assertIn('request.user.pk', line)
        self.assertEqual(shelves, 6)
