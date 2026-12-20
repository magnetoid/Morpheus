"""A product's specifications: its `specs` metafields, in the order they were added."""

from __future__ import annotations

from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from djmoney.money import Money

from core.hooks import MorpheusEvents, hook_registry
from plugins.installed.catalog.models import Product
from plugins.installed.metafields.models import Metafield
from plugins.installed.metafields.specs import product_specs
from plugins.registry import app_registry


def add(product, key, value, *, label='', minutes=0):
    Metafield.objects.set(product, namespace='specs', key=key, value=value)
    Metafield.objects.filter(namespace='specs', key=key, object_id=str(product.pk)).update(
        description=label, created_at=timezone.now() + timedelta(minutes=minutes)
    )


class ProductSpecsTests(TestCase):
    def setUp(self):
        self.chamber = Product.objects.create(
            name='Oxy chamber',
            slug='oxy-chamber',
            sku='OXY',
            price=Money(9000, 'EUR'),
            status='active',
            description='<p>A chamber.</p>',
        )
        add(self.chamber, 'pressure', '1.5 ATA', minutes=1)
        add(self.chamber, 'chamber_type', 'Hard shell', label='Type', minutes=2)
        add(self.chamber, 'seats', '2', minutes=3)
        Metafield.objects.set(self.chamber, namespace='seo', key='note', value='not a spec')

    def test_specs_in_the_order_they_were_added(self):
        self.assertEqual(
            product_specs(self.chamber),
            [
                {'label': 'Pressure', 'value': '1.5 ATA'},
                {'label': 'Type', 'value': 'Hard shell'},
                {'label': 'Seats', 'value': '2'},
            ],
        )

    def test_a_graphql_dict_or_a_pk_reads_the_same(self):
        self.assertEqual(len(product_specs({'_id': str(self.chamber.pk)})), 3)
        self.assertEqual(len(product_specs(str(self.chamber.pk))), 3)
        self.assertEqual(product_specs(None), [])

    def test_the_card_gets_the_first_two(self):
        meta = hook_registry.filter(MorpheusEvents.PRODUCT_CARD_META, {}, product=self.chamber)
        self.assertEqual([s['label'] for s in meta['specs']], ['Pressure', 'Type'])

    def test_the_product_page_shows_the_table(self):
        body = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('data-product-specs', body)
        self.assertIn('Hard shell', body)
        self.assertNotIn('not a spec', body)

    def test_a_product_without_specs_shows_no_table(self):
        Product.objects.create(
            name='Plain', slug='plain', sku='PLAIN', price=Money(5, 'EUR'), status='active'
        )
        body = self.client.get('/products/plain/').content.decode()
        self.assertNotIn('data-product-specs', body)

    def test_nothing_while_the_app_is_off(self):
        app_registry._active.discard('metafields')
        self.addCleanup(app_registry._active.add, 'metafields')
        meta = hook_registry.filter(MorpheusEvents.PRODUCT_CARD_META, {}, product=self.chamber)
        self.assertNotIn('specs', meta)
        body = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertNotIn('data-product-specs', body)
