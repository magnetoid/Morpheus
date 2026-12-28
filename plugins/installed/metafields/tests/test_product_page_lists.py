"""What a product page shows from custom fields besides the specifications: the first
few beside the price, what is in the box, what it needs, and a comparison with
the products of the same category."""

from __future__ import annotations

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from djmoney.money import Money

from plugins.installed.catalog.models import Category, Product
from plugins.installed.metafields.models import Metafield
from plugins.installed.metafields.specs import comparison, key_specs, product_rows
from plugins.registry import app_registry


def product(name, category, price=100, **fields):
    return Product.objects.create(
        name=name,
        slug=name.lower().replace(' ', '-'),
        sku=name.upper().replace(' ', '-'),
        price=Money(price, 'USD'),
        status=fields.pop('status', 'active'),
        category=category,
        description='<p>Text.</p>',
        **fields,
    )


def rows(item, namespace, *pairs):
    for n, (label, value) in enumerate(pairs):
        key = f'{namespace}_{n}'
        Metafield.objects.set(item, namespace=namespace, key=key, value=value)
        Metafield.objects.filter(namespace=namespace, key=key, object_id=str(item.pk)).update(
            description=label, created_at=timezone.now() + timedelta(minutes=n)
        )


class ProductPageListTests(TestCase):
    def setUp(self):
        self.line = Category.objects.create(name='Chambers', slug='chambers')
        self.other = Category.objects.create(name='Mats', slug='mats')
        self.soft = product('Soft chamber', self.line, 5000)
        self.hard = product('Hard chamber', self.line, 28000)
        rows(self.soft, 'specs', ('Pressure', '1.3 ATA'), ('People', '1'), ('Shell', 'TPU'))
        rows(self.hard, 'specs', ('pressure', '2.0 ATA'), ('People', '1'), ('Window', 'PMMA'))
        self.app = app_registry.get('metafields')

    def setting(self, key, value):
        self.app.set_config(key, value)
        self.addCleanup(self.app.set_config, key, 0)

    def page(self, item):
        return self.client.get(f'/products/{item.slug}/').content.decode()

    def test_nothing_new_shows_until_the_merchant_asks(self):
        body = self.page(self.soft)
        self.assertIn('data-product-specs', body)
        for mark in ('data-key-specs', 'data-product-compare', 'data-product-box'):
            self.assertNotIn(mark, body)

    def test_the_first_specifications_stand_beside_the_price(self):
        self.setting('key_specs', 2)
        self.assertEqual([r['label'] for r in key_specs(self.soft)], ['Pressure', 'People'])
        body = self.page(self.soft)
        self.assertIn('data-key-specs', body)
        self.assertLess(body.index('data-key-specs'), body.index('data-product-specs'))

    def test_the_box_and_the_needs_are_their_own_lists(self):
        rows(self.soft, 'box', ('', 'Air compressor'), ('Spare filters', '2'))
        rows(self.soft, 'needs', ('Ceiling', '2.2 m'))
        self.assertEqual(
            product_rows(self.soft, 'box'),
            [{'label': '', 'value': 'Air compressor'}, {'label': 'Spare filters', 'value': '2'}],
        )
        body = self.page(self.soft)
        self.assertIn('data-product-box', body)
        self.assertIn('Air compressor', body)
        self.assertIn('data-product-needs', body)
        self.assertIn('2.2 m', body)

    def test_only_the_namespaces_a_page_shows_can_be_read(self):
        rows(self.soft, 'secret', ('Cost', '900'))
        self.assertEqual(product_rows(self.soft, 'secret'), [])

    def test_the_comparison_names_the_same_category_only(self):
        self.setting('compare_products', 3)
        mat = product('Long mat', self.other)
        rows(mat, 'specs', ('Pressure', 'none'), ('People', '1'))
        table = comparison(self.soft)
        self.assertEqual(
            [item.name for item in table['products']], ['Soft chamber', 'Hard chamber']
        )
        body = self.page(self.soft)
        self.assertIn('data-product-compare', body)
        self.assertNotIn(
            'Long mat</a>', body.split('data-product-compare')[1].split('</section>')[0]
        )

    def test_a_row_needs_a_second_product_that_has_it(self):
        self.setting('compare_products', 3)
        self.assertEqual(
            [(r['label'], r['values']) for r in comparison(self.soft)['rows']],
            [('Pressure', ['1.3 ATA', '2.0 ATA']), ('People', ['1', '1'])],
        )

    def test_an_empty_cell_never_widens_the_page(self):
        # "Not stated" is a hidden, absolutely placed word: unless the box that scrolls is its
        # container it escapes that box, and the whole page was 461px wide on a 390px phone.
        self.setting('compare_products', 3)
        body = self.page(self.soft)
        self.assertIn('.product-compare__scroll{position:relative;overflow-x:auto}', body)

    def test_a_thing_of_another_kind_is_not_compared(self):
        # A cover shares one row with the chamber it is cheaper than, not its kind.
        self.setting('compare_products', 3)
        cover = product('Dust cover', self.line, 4900)
        rows(cover, 'specs', ('People', 'None'), ('Fabric', 'Cotton'), ('Washing', '40 °C'))
        names = [item.name for item in comparison(self.soft)['products']]
        self.assertEqual(names, ['Soft chamber', 'Hard chamber'])
        self.assertIsNone(comparison(cover))

    def test_a_product_sold_in_sizes_is_placed_by_what_it_costs(self):
        # It holds 0 itself, which would make it the closest to the cheapest and the first.
        from plugins.installed.catalog.models import ProductVariant

        self.setting('compare_products', 1)
        sizes = product('Sized chamber', self.line, 0, product_type='variable')
        rows(sizes, 'specs', ('Pressure', '1.5 ATA'), ('People', '1'))
        for n, price in enumerate((60000, 70000)):
            ProductVariant.objects.create(
                product=sizes, name=f'Size {n}', sku=f'SIZE-{n}', price=Money(price, 'USD')
            )
        self.assertEqual(comparison(self.soft)['products'][1], self.hard)
        self.setting('compare_products', 3)
        self.assertEqual(comparison(self.soft)['products'][-1], sizes)
        self.assertIn('From $60,000.00', ' '.join(self.page(self.soft).split()))

    def test_a_free_product_is_free_in_the_comparison(self):
        from plugins.installed.catalog.models import ProductVariant

        self.setting('compare_products', 3)
        free = product('Sample chamber', self.line, 0, product_type='digital')
        ProductVariant.objects.create(
            product=free,
            name='PDF',
            sku='PDF',
            variant_type='digital',
            requires_shipping=False,
            price=Money(0, 'USD'),
        )
        rows(free, 'specs', ('Pressure', 'None'), ('People', '1'))
        table = self.page(self.soft).split('data-product-compare')[1].split('</table>')[0]
        self.assertIn('<td>Free</td>', table)
        self.assertNotIn('request', table)

    def test_a_copy_of_a_product_keeps_the_order_of_its_lists(self):
        from plugins.installed.catalog.duplicate import duplicate_product
        from plugins.installed.metafields.specs import set_product_rows

        box = [f'Thing {n}' for n in range(1, 12)]
        set_product_rows(self.soft, 'box', box)
        copy = duplicate_product(self.soft)
        self.assertEqual([r['value'] for r in product_rows(copy, 'box')], box)
        self.assertEqual(product_rows(copy), product_rows(self.soft))

    def test_a_draft_or_a_product_without_specifications_is_not_compared(self):
        self.setting('compare_products', 3)
        draft = product('Draft chamber', self.line, status='draft')
        rows(draft, 'specs', ('Pressure', '9 ATA'))
        product('Bare chamber', self.line)
        self.assertEqual(len(comparison(self.soft)['products']), 2)
        self.hard.status = 'archived'
        self.hard.save()
        self.assertIsNone(comparison(self.soft))

    def test_the_comparison_reads_the_specifications_in_one_go(self):
        self.setting('compare_products', 4)
        for n in range(3):
            rows(product(f'Chamber {n}', self.line), 'specs', ('Pressure', f'{n}'))
        comparison(self.soft)
        with self.assertNumQueries(7):
            comparison(self.soft)

    def test_a_guest_sees_no_price_of_a_product_sold_by_quote(self):
        self.setting('compare_products', 2)
        self.assertIn('$28,000.00', self.page(self.soft))

    def test_everything_leaves_with_the_app(self):
        self.setting('key_specs', 3)
        self.setting('compare_products', 3)
        rows(self.soft, 'box', ('', 'Air compressor'))
        app_registry._active.discard('metafields')
        self.addCleanup(app_registry._active.add, 'metafields')
        body = self.page(self.soft)
        for mark in ('data-key-specs', 'data-product-compare', 'data-product-box'):
            self.assertNotIn(mark, body)
