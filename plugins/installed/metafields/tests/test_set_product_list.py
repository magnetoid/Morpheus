"""A product page's list is written whole and in order (``metafields.set_product_list``)."""

from __future__ import annotations

from django.test import TestCase
from djmoney.money import Money

from morpheus.core import ToolError
from plugins.installed.catalog.models import Product
from plugins.installed.metafields.agent_tools import metafields_set_product_list_tool as tool
from plugins.installed.metafields.models import Metafield
from plugins.installed.metafields.specs import product_rows


class SetProductListTests(TestCase):
    def setUp(self):
        self.mat = Product.objects.create(
            name='Mat', slug='mat', sku='MAT', price=Money(90, 'USD'), status='active'
        )

    def write(self, name, *rows, **which):
        rows = [r if isinstance(r, dict) else {'label': r[0], 'value': r[1]} for r in rows]
        return tool.invoke({'slug': 'mat', **which, 'list': name, 'rows': rows}).output

    def shown(self, name='specs'):
        return [(r['label'], r['value']) for r in product_rows(self.mat, name)]

    def test_the_page_shows_the_rows_as_sent(self):
        rows = [('Weight', '6 kg'), ('Outside size', '180 × 60 × 3 cm'), ('CO₂ (inside)', 'None')]
        self.assertEqual(self.write('specs', *rows)['rows'], 3)
        self.assertEqual(self.shown(), rows)

    def test_a_list_is_replaced_and_another_is_left_alone(self):
        self.write('needs', ('Power', 'One socket'))
        self.write('specs', ('Weight', '6 kg'), ('Colour', 'Navy'))
        self.write('specs', ('Colour', 'Cream'))
        self.assertEqual(self.shown(), [('Colour', 'Cream')])
        self.assertEqual(self.shown('needs'), [('Power', 'One socket')])
        self.write('specs')
        self.assertEqual(self.shown(), [])

    def test_a_thing_in_the_box_needs_no_label(self):
        self.write('box', {'value': 'Mat'}, {'value': 'Controller'})
        self.assertEqual(self.shown('box'), [('', 'Mat'), ('', 'Controller')])

    def test_what_cannot_be_shown_changes_nothing(self):
        self.write('specs', ('Weight', '6 kg'))
        for rows in (
            [('', '6 kg')],
            [('Weight', ' ')],
            [('Weight', '6 kg'), ('weight', '7 kg')],
        ):
            with self.subTest(rows), self.assertRaises(ToolError):
                self.write('specs', *rows)
        with self.assertRaises(ToolError):
            tool.invoke({'slug': 'no-such', 'list': 'specs', 'rows': []})
        self.assertEqual(self.shown(), [('Weight', '6 kg')])

    def test_other_custom_fields_of_the_product_stay(self):
        Metafield.objects.set(self.mat, namespace='', key='note', value='Ours')
        self.write('specs', ('Weight', '6 kg'))
        self.assertEqual(Metafield.objects.for_obj(self.mat)['note'], 'Ours')

    def test_an_outside_token_sees_the_tool(self):
        from plugins.installed.agent_mcp.servers import ADMIN_REGISTRY_TOOLS

        self.assertIn('metafields.set_product_list', ADMIN_REGISTRY_TOOLS)
