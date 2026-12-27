"""Which products are sold by quote (v0.228.0)."""

from django.test import TestCase
from djmoney.money import Money

from core.quote_only import by_quote
from plugins.installed.catalog.models import Product
from plugins.installed.quote_requests import selling
from plugins.registry import app_registry


def make_product(slug='chamber', product_type='simple', price=0):
    return Product.objects.create(
        name=slug.title(),
        slug=slug,
        sku=slug.upper(),
        price=Money(price, 'USD'),
        status='active',
        product_type=product_type,
    )


def set_mode(test, mode):
    plugin = app_registry.get('quote_requests')
    old = plugin.get_config_value('sell_by_quote', 'marked')
    plugin.set_config('sell_by_quote', mode)
    test.addCleanup(plugin.set_config, 'sell_by_quote', old)


class SellingTests(TestCase):
    def test_an_unmarked_product_sells_as_usual(self):
        self.assertFalse(by_quote(make_product()))

    def test_a_marked_product_is_sold_by_quote(self):
        product = make_product()
        self.assertTrue(selling.mark(product, True))
        self.assertTrue(by_quote(product))
        self.assertFalse(selling.mark(product, False))
        self.assertFalse(by_quote(product))

    def test_price_never_decides(self):
        self.assertFalse(by_quote(make_product(price=0)))
        self.assertFalse(by_quote(make_product('priced', price=9000)))

    def test_all_covers_goods_never_a_service(self):
        set_mode(self, 'all')
        self.assertTrue(by_quote(make_product()))
        self.assertFalse(by_quote(make_product('tour', product_type='service')))

    def test_none_sells_everything_at_its_price_and_keeps_the_marks(self):
        product = make_product()
        selling.mark(product, True)
        set_mode(self, 'none')
        self.assertFalse(by_quote(product))
        self.assertEqual(selling.all_sold_by_quote(), {'all': False, 'ids': []})
        self.assertEqual(selling.quote_products(), [])
        set_mode(self, 'marked')
        self.assertTrue(by_quote(product))

    def test_a_marked_service_is_not_sold_by_quote(self):
        tour = make_product('tour', product_type='service')
        selling.mark(tour, True)
        self.assertFalse(by_quote(tour))

    def test_switched_off_the_app_sells_as_usual(self):
        product = make_product()
        selling.mark(product, True)
        app_registry._active.discard('quote_requests')
        self.addCleanup(app_registry._active.add, 'quote_requests')
        self.assertFalse(by_quote(product))
