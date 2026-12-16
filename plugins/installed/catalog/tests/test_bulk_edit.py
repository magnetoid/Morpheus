"""One change to many products: price by a percentage, tags, categories."""

from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.test import TestCase
from djmoney.money import Money

from core.agents.tools import ToolError
from plugins.installed.catalog.bulk_edit import BulkEditError, bulk_edit, new_price
from plugins.installed.catalog.models import Category, PriceHistory, Product, ProductVariant


class NewPriceTests(TestCase):
    def test_percentages_and_rounding(self):
        for price, pct, rounding, want in (
            ('10.00', '10', 'exact', '11.00'),
            ('9.99', '-15', 'exact', '8.49'),
            ('10.00', '10', 'ninety_nine', '10.99'),
            ('10.00', '-10', 'ninety_nine', '8.99'),
            ('0.40', '10', 'ninety_nine', '0.99'),
            # Rounding never turns a cut into a rise, or a rise into a cut.
            ('15.70', '-1', 'ninety_nine', '15.70'),
            ('10.00', '2', 'ninety_nine', '10.00'),
            ('0.50', '-10', 'whole', '0.50'),
            ('10.00', '3', 'whole', '10.00'),
            ('0.01', '-90', 'exact', '0.01'),  # never down to free
        ):
            got = new_price(Money(price, 'EUR'), Decimal(pct), rounding)
            self.assertEqual(got, Money(want, 'EUR'), (price, pct, rounding))

    def test_a_currency_without_cents(self):
        self.assertEqual(
            new_price(Money(1000, 'JPY'), Decimal('3.33'), 'exact'), Money(1033, 'JPY')
        )


class BulkEditTests(TestCase):
    def setUp(self):
        self.a = Product.objects.create(
            name='A', slug='a', sku='A', price=Money(10, 'EUR'), status='active'
        )
        self.b = Product.objects.create(
            name='B', slug='b', sku='B', price=Money(0, 'EUR'), status='active'
        )
        self.own = ProductVariant.objects.create(
            product=self.a, name='L', sku='A-L', price=Money(20, 'EUR')
        )
        self.inherits = ProductVariant.objects.create(product=self.a, name='S', sku='A-S')
        self.category = Category.objects.create(name='Tools', slug='tools')
        self.all = Product.objects.filter(pk__in=[self.a.pk, self.b.pk])

    def _reload(self):
        for o in (self.a, self.b, self.own, self.inherits):
            o.refresh_from_db()

    def test_price_moves_products_and_variants_that_have_one(self):
        result = bulk_edit(self.all, price_percent=Decimal('10'))
        self._reload()
        self.assertEqual(self.a.price, Money(11, 'EUR'))
        self.assertEqual(self.own.price, Money(22, 'EUR'))
        self.assertIsNone(self.inherits.price)
        self.assertEqual(self.b.price, Money(0, 'EUR'))  # free stays free
        self.assertEqual((result.products, result.prices), (2, 2))

    def test_the_change_is_in_the_price_history(self):
        before = PriceHistory.objects.filter(product=self.a).count()
        bulk_edit(self.all, price_percent=Decimal('-10'))
        self.assertGreater(PriceHistory.objects.filter(product=self.a).count(), before)

    def test_tags_and_categories(self):
        self.a.tags.add('old', 'kept')
        bulk_edit(
            self.all,
            add_tags=['new'],
            remove_tags=['OLD'],
            category=self.category,
        )
        self._reload()
        self.assertEqual(sorted(self.a.tags.names()), ['kept', 'new'])
        self.assertEqual(self.b.category, self.category)

    def test_also_listed_in_keeps_the_main_category(self):
        self.a.category = other = Category.objects.create(name='Other', slug='other')
        self.a.save()
        bulk_edit(self.all, also_in=self.category)
        self._reload()
        self.assertEqual(self.a.category, other)
        self.assertEqual(list(self.a.additional_categories.all()), [self.category])

    def test_the_other_apps_hear_of_each_product(self):
        with mock.patch('plugins.installed.catalog.signals.hook_registry.fire') as fire:
            bulk_edit(self.all, add_tags=['x'])
        told = {c.kwargs['product'].pk for c in fire.call_args_list if 'product' in c.kwargs}
        self.assertEqual(told, {self.a.pk, self.b.pk})

    def test_nothing_to_do_and_nonsense_are_refused(self):
        for kw in (
            {},
            {'price_percent': Decimal('0')},
            {'price_percent': Decimal('-100')},
            {'price_percent': Decimal('5000')},
            {'price_percent': Decimal('NaN')},
            {'price_percent': Decimal('5'), 'rounding': 'odd'},
        ):
            with self.assertRaises(BulkEditError, msg=str(kw)):
                bulk_edit(self.all, **kw)

    def test_the_search_index_hears_after_the_commit(self):
        with (
            mock.patch(
                'plugins.installed.catalog.search.tasks.upsert_product_task.delay'
            ) as queued,
            self.captureOnCommitCallbacks(execute=True),
        ):
            bulk_edit(self.all, price_percent=Decimal('10'))
            queued.assert_not_called()
        self.assertTrue(queued.called)

    def test_one_failure_changes_nothing(self):
        Product.objects.filter(pk=self.b.pk).update(price=Decimal('999999999999.00'))
        with self.assertRaises(BulkEditError):
            bulk_edit(self.all, price_percent=Decimal('900'))
        self._reload()
        self.assertEqual(self.a.price, Money(10, 'EUR'))


class BulkEditToolTests(TestCase):
    def setUp(self):
        self.p = Product.objects.create(
            name='A', slug='a', sku='A', price=Money(10, 'EUR'), status='active'
        )

    def _run(self, **kw):
        from plugins.installed.catalog.agent_tools import products_bulk_edit_tool

        return products_bulk_edit_tool.invoke({'products': ['a'], **kw})

    def test_it_changes_the_named_products(self):
        out = self._run(price_percent=10, add_tags=['x']).output
        self.p.refresh_from_db()
        self.assertEqual(self.p.price, Money(11, 'EUR'))
        self.assertEqual(out['products'], 1)

    def test_an_unknown_product_stops_it(self):
        with self.assertRaises(ToolError) as caught:
            self._run(products=['a', 'nope'], price_percent=10)
        self.assertIn('nope', str(caught.exception))
        self.p.refresh_from_db()
        self.assertEqual(self.p.price, Money(10, 'EUR'))

    def test_the_agents_price_cap_applies(self):
        with (
            mock.patch(
                'plugins.installed.catalog.agent_tools.max_price_change_pct', return_value=5.0
            ),
            self.assertRaises(ToolError),
        ):
            self._run(price_percent=10)

    def test_rounding_does_not_pass_the_price_cap(self):
        Product.objects.filter(pk=self.p.pk).update(price='0.50')
        cap = mock.patch(
            'plugins.installed.catalog.agent_tools.max_price_change_pct', return_value=10.0
        )
        with cap, self.assertRaises(ToolError):
            self._run(price_percent=5, rounding='whole')
        # A cent of rounding is no breach: 9.99 + 10% is 10.989, stored as 10.99.
        Product.objects.filter(pk=self.p.pk).update(price='9.99')
        with cap:
            self._run(price_percent=10)
        self.p.refresh_from_db()
        self.assertEqual(self.p.price, Money('10.99', 'EUR'))

    def test_it_asks_the_merchant_first(self):
        from plugins.installed.catalog.agent_tools import products_bulk_edit_tool

        self.assertTrue(products_bulk_edit_tool.requires_approval)
