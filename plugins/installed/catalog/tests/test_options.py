"""Variants made from options: sizes × colours (``catalog/options.py``)."""

from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from djmoney.money import Money

from core.agents.tools import ToolError
from plugins.installed.catalog.agent_tools import products_create_variants_tool
from plugins.installed.catalog.models import Attribute, AttributeValue, Product, ProductVariant
from plugins.installed.catalog.options import (
    OptionError,
    create_variants,
    option_value,
    options_of,
    product_options,
)
from plugins.installed.catalog.variants import ensure_stock_variant, variant_axes
from plugins.installed.inventory.models import StockLevel

SIZE, COLOUR = 'Size', 'Colour'


class _Case(TestCase):
    def setUp(self):
        self.product = Product.objects.create(
            name='Shirt', slug='shirt', sku='SHIRT', price=Money(20, 'EUR'), status='active'
        )

    def make(self, *options, **kwargs):
        return create_variants(self.product, list(options), **kwargs)

    def names(self):
        return list(
            self.product.variants.filter(is_active=True)
            .order_by('sort_order')
            .values_list('name', flat=True)
        )


class CreateVariantsTests(_Case):
    def test_every_combination_becomes_a_variant(self):
        result = self.make((SIZE, ['S', 'M']), (COLOUR, ['Red', 'Blue']))
        self.assertEqual(len(result.created), 4)
        self.assertEqual(self.names(), ['S / Red', 'S / Blue', 'M / Red', 'M / Blue'])
        first = self.product.variants.get(name='S / Red')
        self.assertEqual(variant_axes(first), {'size': 'S', 'color': 'Red'})
        self.assertEqual(first.sku, 'SHIRT-S-RED')
        self.product.refresh_from_db()
        self.assertEqual(self.product.product_type, 'variable')

    def test_a_variant_keeps_the_price_the_editor_will_zero_on_the_product(self):
        self.make((SIZE, ['S']))
        self.assertEqual(self.product.variants.get().price, Money(20, 'EUR'))

    def test_a_typed_price_is_in_the_products_currency(self):
        self.make((SIZE, ['S']), price=Decimal('25'))
        self.assertEqual(self.product.variants.get().price, Money(25, 'EUR'))

    def test_asked_twice_it_makes_them_once(self):
        self.make((SIZE, ['S', 'M']))
        result = self.make((SIZE, ['s', 'M', 'L']))
        self.assertEqual([v.name for v in result.created], ['L'])
        self.assertEqual(result.kept, 2)
        self.assertEqual(self.names(), ['S', 'M', 'L'])

    def test_a_kept_variant_is_not_touched(self):
        self.make((SIZE, ['S']))
        self.product.variants.update(price=Decimal('99'), is_active=False)
        self.make((SIZE, ['S', 'M']), price=Decimal('10'))
        kept = self.product.variants.get(name='S')
        self.assertEqual((kept.price, kept.is_active), (Money(99, 'EUR'), False))

    def test_a_typed_size_counts_as_the_size_option(self):
        ProductVariant.objects.create(product=self.product, name='Medium', sku='M1', size='M')
        result = self.make((SIZE, ['S', 'M']))
        self.assertEqual([v.name for v in result.created], ['S'])

    def test_a_new_option_gives_the_variants_there_its_first_value(self):
        self.make((SIZE, ['S', 'M']))
        self.make((SIZE, ['S', 'M']), (COLOUR, ['Red', 'Blue']))
        self.assertCountEqual(self.names(), ['S / Red', 'S / Blue', 'M / Red', 'M / Blue'])
        self.assertEqual(self.product.variants.count(), 4)
        self.assertEqual(self.product.variants.get(name='S / Red').sku, 'SHIRT-S')

    def test_an_option_in_use_cannot_be_left_out(self):
        self.make((SIZE, ['S']), (COLOUR, ['Red']))
        with self.assertRaisesMessage(OptionError, 'Colour'):
            self.make((SIZE, ['S', 'M']))
        self.assertEqual(self.product.variants.count(), 1)

    def test_a_variant_with_no_option_stays_beside_them(self):
        ProductVariant.objects.create(product=self.product, name='Gift box', sku='BOX')
        self.make((SIZE, ['S']))
        box = self.product.variants.get(sku='BOX')
        self.assertTrue(box.is_active)
        self.assertEqual(options_of(box), {})

    def test_the_hidden_default_variant_is_switched_off(self):
        default = ensure_stock_variant(self.product)
        result = self.make((SIZE, ['S']))
        default.refresh_from_db()
        self.assertFalse(default.is_active)
        self.assertEqual(result.retired, default)

    def test_stock_is_counted_for_each_new_variant(self):
        self.make((SIZE, ['S', 'M']), stock=5)
        self.assertEqual(
            list(StockLevel.objects.values_list('quantity', flat=True)),
            [5, 5],
        )

    def test_a_download_makes_downloads(self):
        self.product.product_type = 'digital'
        self.product.requires_shipping = False
        self.product.save()
        self.make(('Format', ['PDF', 'EPUB']))
        for variant in self.product.variants.all():
            self.assertEqual((variant.variant_type, variant.requires_shipping), ('digital', False))

    def test_a_taken_sku_is_numbered(self):
        other = Product.objects.create(name='X', slug='x', sku='X', price=Money(1, 'EUR'))
        ProductVariant.objects.create(product=other, name='S', sku='SHIRT-S')
        self.make((SIZE, ['S']))
        self.assertEqual(self.product.variants.get().sku, 'SHIRT-S-2')

    def test_what_cannot_be_made_is_refused_whole(self):
        many = [str(n) for n in range(101)]
        for options in (
            [],
            [(SIZE, [])],
            [('', ['S'])],
            [(SIZE, ['S']), ('size', ['M'])],
            [(SIZE, many)],
            [(n, ['1']) for n in 'abcd'],
            [(SIZE, ['x' * 101])],
        ):
            with self.subTest(options=str(options)[:60]), self.assertRaises(OptionError):
                create_variants(self.product, options)
        self.assertFalse(self.product.variants.exists())
        self.assertFalse(Attribute.objects.exists())

    def test_a_booking_has_no_options(self):
        self.product.product_type = 'service'
        self.product.save()
        with self.assertRaises(OptionError):
            self.make((SIZE, ['S']))

    def test_the_options_are_read_back_in_their_order(self):
        self.make((SIZE, ['S', 'M']), (COLOUR, ['Red']))
        self.assertEqual(product_options(self.product), [(SIZE, ['S', 'M']), (COLOUR, ['Red'])])


class OptionValueTests(TestCase):
    def test_values_whose_addresses_would_be_equal_stay_apart(self):
        five, half = option_value('Size', '55'), option_value('Size', '5.5')
        self.assertNotEqual(five, half)
        self.assertNotEqual(five.slug, half.slug)
        self.assertEqual(Attribute.objects.count(), 1)

    def test_a_name_in_cyrillic_gets_an_address(self):
        value = option_value('Боја', 'Црвена')
        self.assertTrue(value.slug and value.attribute.slug)
        self.assertEqual(option_value('боја', 'црвена'), value)

    def test_an_attribute_the_store_has_is_used(self):
        mine = Attribute.objects.create(name='Colour', slug='colour')
        red = AttributeValue.objects.create(attribute=mine, name='Red', slug='red')
        self.assertEqual(option_value('COLOUR', 'red'), red)
        mine.refresh_from_db()
        self.assertTrue(mine.is_variant)


class ToolTests(_Case):
    def test_linda_makes_them(self):
        result = products_create_variants_tool.invoke(
            {'slug': 'shirt', 'options': [{'name': 'Size', 'values': ['S', 'M']}]}
        )
        self.assertEqual(len(result.output['created']), 2)
        self.assertTrue(products_create_variants_tool.requires_approval)

    def test_she_hears_why_not(self):
        with self.assertRaises(ToolError):
            products_create_variants_tool.invoke({'slug': 'shirt', 'options': []})
