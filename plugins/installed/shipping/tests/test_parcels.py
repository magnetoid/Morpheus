"""The size a parcel is said to have: from its products, else the store's default box."""

from __future__ import annotations

from types import SimpleNamespace

from django.test import SimpleTestCase

from plugins.installed.shipping.parcels import parcel_size_cm


def _line(qty=1, size=None, unit='cm', variant=None):
    side = dict(zip(('length', 'width', 'height'), size or (None,) * 3, strict=True))
    own = SimpleNamespace(**dict(zip(side, variant, strict=True))) if variant else None
    return SimpleNamespace(product=SimpleNamespace(size_unit=unit, **side), variant=own), qty


def _size(lines, **cfg):
    found = parcel_size_cm(lines, cfg)
    return tuple(float(x) for x in found) if found else None


BOX = {'default_parcel_length': 30, 'default_parcel_width': '20', 'default_parcel_height': 5}


class ParcelSizeTests(SimpleTestCase):
    def test_one_product_is_its_own_size_whichever_way_it_was_typed(self):
        self.assertEqual(_size([_line(size=(2, 20, 13))]), (20, 13, 2))

    def test_units_are_stacked_flat(self):
        self.assertEqual(_size([_line(3, (20, 13, 2)), _line(1, (24, 10, 4))]), (24, 13, 10))

    def test_a_tall_stack_goes_in_two_piles(self):
        length, width, height = _size([_line(40, (20, 13, 2))])
        self.assertLessEqual(length, 45)
        self.assertGreaterEqual(length * width * height, 40 * 20 * 13 * 2)

    def test_inches_and_a_variants_own_size(self):
        self.assertEqual(_size([_line(size=(10, 5, 1), unit='in')]), (25.4, 12.7, 2.54))
        self.assertEqual(_size([_line(size=(20, 13, 2), variant=(25, 16, 3))]), (25, 16, 3))
        # Half a size is no size: the product's stands in.
        self.assertEqual(_size([_line(size=(20, 13, 2), variant=(25, None, 3))]), (20, 13, 2))

    def test_the_default_box_stands_in_for_products_without_a_size(self):
        self.assertIsNone(_size([_line()]))
        self.assertEqual(_size([_line()], **BOX), (30, 20, 5))
        self.assertEqual(_size([_line(), _line(1, (40, 10, 2))], **BOX), (40, 20, 5))
        self.assertEqual(_size([_line(1, (12, 10, 2))], **BOX), (12, 10, 2))
        self.assertIsNone(_size([_line()], **{**BOX, 'default_parcel_width': ''}))
        self.assertIsNone(_size([_line()], **{**BOX, 'default_parcel_width': 'x'}))
