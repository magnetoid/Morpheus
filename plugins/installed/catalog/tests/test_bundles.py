"""What a bundle holds (v0.232.0): `catalog/bundles.py` is the one writer, used by the
product editor's card and Linda's `products.set_bundle`."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog import bundles
from plugins.installed.catalog.models import BundleComponent, Product, ProductVariant
from plugins.installed.catalog.variants import ensure_stock_variant


def _product(slug, **kw):
    kw.setdefault('price', 10)
    kw.setdefault('status', 'active')
    return Product.objects.create(name=slug.title(), slug=slug, sku=slug.upper(), **kw)


class SetComponentsTests(TestCase):
    def setUp(self):
        self.kit = _product('kit', product_type='bundle')
        self.lamp = _product('lamp')
        self.shirt = _product('shirt', product_type='variable')
        self.red = ProductVariant.objects.create(
            product=self.shirt, name='Red', sku='SHIRT-RED', price=Money(Decimal('5'), 'USD')
        )

    def test_components_are_found_by_sku_slug_or_variant_sku(self):
        bundles.set_components(self.kit, [{'code': 'LAMP', 'quantity': 2}, {'code': 'SHIRT-RED'}])
        rows = bundles.components(self.kit)
        self.assertEqual(
            [(r.product, r.variant, r.quantity) for r in rows],
            [(self.lamp, None, 2), (self.shirt, self.red, 1)],
        )
        bundles.set_components(self.kit, [{'code': 'lamp', 'quantity': 3}])
        self.assertEqual(
            list(
                BundleComponent.objects.filter(bundle=self.kit).values_list('quantity', flat=True)
            ),
            [3],
        )

    def test_an_empty_list_empties_the_bundle(self):
        bundles.set_components(self.kit, [{'code': 'LAMP'}])
        bundles.set_components(self.kit, [])
        self.assertEqual(bundles.components(self.kit), [])

    def test_what_a_bundle_cannot_hold_is_refused_and_nothing_changes(self):
        bundles.set_components(self.kit, [{'code': 'LAMP'}])
        other = _product('other-kit', product_type='bundle')
        trip = _product('trip', product_type='service')
        cases = [
            [{'code': 'KIT'}],  # itself
            [{'code': 'OTHER-KIT'}],  # a bundle inside a bundle
            [{'code': 'TRIP'}],  # a service
            [{'code': 'NOPE'}],  # nothing by that code
            [{'code': 'LAMP', 'quantity': 0}],
            [{'code': 'LAMP', 'quantity': 100}],
            [{'code': 'LAMP'}, {'code': 'lamp'}],  # the same thing twice
            [{'code': 'SHIRT'}],  # a product sold in several forms needs its variant
        ]
        for rows in cases:
            with self.subTest(rows=rows), self.assertRaises(bundles.BundleError):
                bundles.set_components(self.kit, rows)
        self.assertEqual([r.product for r in bundles.components(self.kit)], [self.lamp])
        self.assertTrue(other.pk and trip.pk)

    def test_only_a_bundle_holds_components(self):
        with self.assertRaises(bundles.BundleError):
            bundles.set_components(self.lamp, [{'code': 'SHIRT-RED'}])

    def test_at_most_twenty_lines(self):
        codes = [_product(f'p{i}').sku for i in range(21)]
        with self.assertRaises(bundles.BundleError):
            bundles.set_components(self.kit, [{'code': c} for c in codes])


class StockLinesTests(TestCase):
    def test_a_bundle_counts_its_components_and_anything_else_counts_itself(self):
        kit = _product('kit', product_type='bundle')
        lamp = _product('lamp')
        lamp_variant = ensure_stock_variant(lamp)
        bundles.set_components(kit, [{'code': 'LAMP', 'quantity': 2}])
        self.assertEqual(bundles.stock_lines(kit, None, 3), [(lamp_variant, 6)])
        self.assertEqual(bundles.stock_lines(lamp, lamp_variant, 3), [(lamp_variant, 3)])

    def test_an_empty_bundle_counts_itself(self):
        kit = _product('kit', product_type='bundle')
        own = ensure_stock_variant(kit)
        self.assertEqual(bundles.stock_lines(kit, None, 1), [(own, 1)])

    def test_a_component_that_counts_no_stock_is_left_out(self):
        kit = _product('kit', product_type='bundle')
        lamp = _product('lamp', track_inventory=False)
        ensure_stock_variant(lamp)
        bundles.set_components(kit, [{'code': 'LAMP'}])
        self.assertEqual(bundles.stock_lines(kit, None, 1), [])
