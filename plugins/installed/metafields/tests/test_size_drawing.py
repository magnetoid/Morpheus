"""A product's outside size, drawn to scale from its own specification."""

from __future__ import annotations

import re

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase
from django.utils import translation
from djmoney.money import Money

from plugins.installed.metafields import size_drawing as sd
from plugins.installed.metafields.models import Metafield
from plugins.registry import app_registry


def rows(value, label='Outside size'):
    return [{'label': 'Weight', 'value': '950 kg'}, {'label': label, 'value': value}]


def numbers(svg: str) -> list[str]:
    return re.findall(r'\b(?:x|y|width|height|x1|x2|y1|y2|r|rx|cx|cy)="([^"]+)"', svg)


class ReadSizeTests(SimpleTestCase):
    def test_every_unit_is_read_as_centimetres(self):
        for text in (
            '185 × 122 × 165 cm',
            '1850x1224x1654 mm, without the wheels',
            '1.85 × 1.22 × 1.65 m',
        ):
            with self.subTest(text=text):
                length, width, height = sd.read(rows(text))
                self.assertEqual((round(length), round(width), round(height)), (185, 122, 165))
        self.assertEqual([round(s) for s in sd.read(rows('10 x 20 x 30 in'))], [25, 51, 76])

    def test_what_is_not_a_size_draws_nothing(self):
        for text in (
            '90 × 225 cm',
            '1,850 × 1,224 × 1,654 mm',
            'About 2 m long',
            '0 × 5 × 5 cm',
            '',
        ):
            with self.subTest(text=text):
                self.assertIsNone(sd.read(rows(text)))
        self.assertIsNone(sd.read(rows('185 × 122 × 165 cm', label='Inside size')))
        self.assertIsNone(sd.read([]))


class DrawingTests(SimpleTestCase):
    def test_a_large_thing_stands_beside_a_person_and_is_seen_from_above(self):
        found = sd.draw(185, 122, 165)
        self.assertEqual((found['reference'], found['flat']), ('person', False))
        self.assertIn('185 cm', found['side'])
        self.assertIn('165 cm', found['side'])
        self.assertIn('122 cm', found['top'])
        # Both views share one scale, so they line up.
        widths = [re.search(r'viewBox="0 0 (\S+) ', found[v])[1] for v in ('side', 'top')]
        self.assertEqual(widths[0], widths[1])

    def test_a_small_thing_stands_beside_a_sheet_of_paper(self):
        found = sd.draw(7.5, 7.5, 23)
        self.assertEqual((found['reference'], found['flat']), ('sheet', False))
        self.assertIn('7.5 cm', found['side'])

    def test_a_flat_thing_is_drawn_from_above_with_the_reference_on_it(self):
        found = sd.draw(180, 60, 3)
        self.assertEqual((found['reference'], found['flat'], found['side']), ('person', True, ''))
        self.assertIn('rotate(', found['top'])

    def test_the_numbers_are_plain_in_every_language(self):
        """An SVG coordinate with a decimal comma is not a number."""
        with translation.override('sr'):
            found = sd.draw(185.4, 122.4, 165.4)
        for value in numbers(found['side'] + found['top']):
            float(value)

    def test_nothing_leaves_the_picture(self):
        for size in (
            (185, 122, 165),
            (400, 200, 210),
            (30, 7, 90),
            (7, 7, 23),
            (180, 60, 3),
            (40, 50, 2),
            (90, 30, 6),
            (125, 20, 1),
            (12, 9, 1),
        ):
            with self.subTest(size=size):
                found = sd.draw(*size)
                for svg in filter(None, (found['side'], found['top'])):
                    width, height = map(
                        float, re.search(r'viewBox="0 0 (\S+) (\S+)"', svg).groups()
                    )
                    box = re.search(
                        r'data-item x="(\S+)" y="(\S+)" width="(\S+)" height="(\S+)"', svg
                    )
                    x, y, w, h = map(float, box.groups())
                    self.assertGreaterEqual(min(x, y), 0)
                    self.assertLess(x + w, width)
                    self.assertLess(y + h, height)
                    lying = re.search(r'translate\((\S+) (\S+)\) rotate\(90\)', svg)
                    if lying:  # the reference reaches as far as it is tall
                        across, up = sd.SHEET if found['reference'] == 'sheet' else sd.PERSON
                        left, middle = map(float, lying.groups())
                        self.assertGreaterEqual(left, 0)
                        self.assertLess(left + up, width)
                        self.assertGreaterEqual(middle - across / 2, 0)
                        self.assertLess(middle + across / 2, height)


class SizeBlockTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from plugins.installed.catalog.models import Product

        cls.product = Product.objects.create(
            name='Seated chamber',
            slug='seated-chamber',
            sku='SC',
            status='active',
            price=Money(9, 'USD'),
        )
        Metafield.objects.set(
            cls.product, namespace='specs', key='outside_size', value='185 × 122 × 165 cm'
        )

    def setUp(self):
        self.addCleanup(cache.clear)
        plugin = app_registry.get('metafields')
        self.addCleanup(plugin.set_config, 'size_drawing', False)

    def page(self) -> str:
        cache.clear()
        return self.client.get('/products/seated-chamber/').content.decode()

    def test_it_waits_for_its_setting(self):
        self.assertNotIn('data-product-size', self.page())
        app_registry.get('metafields').set_config('size_drawing', True)
        html = self.page()
        drawing = html[html.index('data-product-size') :]
        self.assertLess(html.index('data-product-size'), html.index('data-product-specs'))
        self.assertIn('<svg', drawing)
        self.assertIn('role="img"', drawing)
        # The same in inches, for a buyer who thinks in them.
        self.assertIn('73 × 48 × 65 in', drawing)

    def test_a_thin_side_is_never_nothing_in_inches(self):
        app_registry.get('metafields').set_config('size_drawing', True)
        Metafield.objects.filter(namespace='specs', key='outside_size').update(
            value='180 × 60 × 1 cm'
        )
        self.assertIn('71 × 24 × 0.4 in', self.page())
