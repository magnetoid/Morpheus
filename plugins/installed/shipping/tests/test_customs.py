"""Customs: which parcels need a declaration, what it says, and where it is sent."""

# ruff: noqa: PLC0415
from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from djmoney.money import Money

from plugins.installed.shipping.customs import crosses_border
from plugins.installed.shipping.tests.test_labels import (
    ADDRESS,
    ORIGIN,
    LabelTestCase,
    _Answer,
    _shippo,
)


def _to(country, postcode=''):
    return {'country': country, 'zip': postcode}


class BorderTests(SimpleTestCase):
    def test_one_country_or_one_customs_area_is_no_border(self):
        for a, b in (('ME', 'ME'), ('DE', 'FR'), ('FR', 'MC'), ('CH', 'LI'), ('US', 'PR')):
            self.assertFalse(crosses_border(_to(a), _to(b)), f'{a}-{b}')

    def test_anything_else_is(self):
        for a, b in (('ME', 'DE'), ('DE', 'NO'), ('DE', 'GB'), ('US', 'CA')):
            self.assertTrue(crosses_border(_to(a), _to(b)), f'{a}-{b}')

    def test_places_outside_their_countrys_customs_or_vat_area(self):
        self.assertTrue(crosses_border(_to('DE', '10115'), _to('ES', '35001')))
        self.assertFalse(crosses_border(_to('DE', '10115'), _to('ES', '28001')))
        self.assertTrue(crosses_border(_to('IT', '20100'), _to('IT', '23041')))

    def test_overseas_and_military_mail_written_as_the_mainland(self):
        self.assertTrue(crosses_border({'country': 'DE'}, {'country': 'FR', 'zip': '97400'}))
        self.assertTrue(
            crosses_border({'country': 'US', 'zip': '10001'}, {'country': 'US', 'zip': '09012'})
        )
        self.assertFalse(
            crosses_border({'country': 'US', 'zip': '10001'}, {'country': 'US', 'zip': '00901'})
        )

    def test_an_unknown_country_is_no_answer(self):
        self.assertFalse(crosses_border(_to(''), _to('DE')))


class DeclarationTests(LabelTestCase):
    """The fixture ships from Montenegro to Germany: 2 lamps of 0.8 kg at 20 EUR."""

    def _set(self, **values):
        from plugins.models import PluginConfig

        row = PluginConfig.objects.get(plugin_name='shipping')
        row.config = {**row.config, **values}
        row.save()

    def _ship(self, post):
        from plugins.installed.shipping.labels import ship_with_label

        with mock.patch('requests.post', post):
            return self._commit(ship_with_label, self.order)

    def test_shippo_gets_line_totals(self):
        self.lamp.hs_code, self.lamp.origin_country = '940520', 'RS'
        self.lamp.save()
        post, calls = _shippo()
        self._ship(post)
        declared = calls[0][1]['json']['customs_declaration']
        self.assertEqual(
            (declared['certify'], declared['certify_signer'], declared['contents_type']),
            (True, 'Mara Signer', 'MERCHANDISE'),
        )
        self.assertEqual(
            declared['items'],
            [
                {
                    'description': 'Lamp',
                    'quantity': 2,
                    'net_weight': '1600',
                    'mass_unit': 'g',
                    'value_amount': '40.00',
                    'value_currency': 'EUR',
                    'origin_country': 'RS',
                    'tariff_number': '940520',
                }
            ],
        )
        self.assertNotIn('eel_pfc', declared)

    def test_easypost_gets_a_customs_record_first(self):
        self._set(shippo_api_key='', easypost_api_key='ep', easypost_default_address=ORIGIN)
        calls = []

        def post(url, **kwargs):
            calls.append((url, kwargs['json']))
            if url.endswith('/customs_infos'):
                return _Answer({'id': 'cstinfo_1'})
            if url.endswith('/buy'):
                return _Answer({'id': 'shp_1', 'postage_label': {'label_url': 'https://x.test/l'}})
            return _Answer({'id': 'shp_1', 'rates': [{'id': 'r', 'rate': '5', 'currency': 'USD'}]})

        self._ship(post)
        info = calls[0][1]['customs_info']
        self.assertEqual(info['customs_signer'], 'Mara Signer')
        (item,) = info['customs_items']
        self.assertEqual((item['quantity'], item['value'], item['currency']), (2, 40.0, 'EUR'))
        self.assertAlmostEqual(item['weight'], 56.438, places=2)
        self.assertEqual(calls[1][1]['shipment']['customs_info'], {'id': 'cstinfo_1'})

    def test_a_label_inside_one_customs_area_declares_nothing(self):
        self._set(
            shippo_default_address={**ORIGIN, 'country': 'AT', 'zip': '1010'}, customs_signer=''
        )
        post, calls = _shippo()
        self._ship(post)
        self.assertNotIn('customs_declaration', calls[0][1]['json'])

    def test_what_is_missing_is_named_before_the_carrier_is_asked(self):
        from plugins.installed.shipping.labels import LabelError
        from plugins.installed.shipping.models import ShippingLabel

        post, calls = _shippo()
        self._set(customs_signer='')
        with self.assertRaisesMessage(LabelError, 'signs customs declarations'):
            self._ship(post)
        self._set(customs_signer='Mara Signer', customs_default_origin='')
        with self.assertRaisesMessage(LabelError, 'country of origin of Lamp'):
            self._ship(post)
        self.assertEqual(calls, [])
        self.assertFalse(ShippingLabel.objects.exists())

    def test_a_gift_line_declares_the_products_price(self):
        from plugins.installed.shipping.customs import declared_lines

        self.item.unit_price = Money(0, 'EUR')
        (line,) = declared_lines([(self.item, 2)])
        self.assertEqual(line['value'], Decimal('40'))

    def test_the_stores_default_code_stands_in(self):
        from plugins.installed.shipping.customs import declared_lines

        self._set(customs_default_hs_code='4901.99')
        (line,) = declared_lines([(self.item, 1)])
        self.assertEqual((line['hs_code'], line['origin']), ('490199', 'ME'))

    def test_a_us_parcel_states_its_export_exemption(self):
        self._set(shippo_default_address={**ORIGIN, 'country': 'US', 'zip': '10001'})
        self.item.unit_price = Money(20, 'USD')
        self.item.save()
        post, calls = _shippo()
        self._ship(post)
        self.assertEqual(calls[0][1]['json']['customs_declaration']['eel_pfc'], 'NOEEI_30_37_a')

    def test_the_parcels_size_reaches_the_carrier(self):
        self.lamp.length, self.lamp.width, self.lamp.height = 30, 20, 10
        self.lamp.save()
        post, calls = _shippo()
        self._ship(post)
        parcel = calls[0][1]['json']['parcels'][0]
        self.assertEqual((parcel['length'], parcel['width'], parcel['height']), ('30', '20', '20'))

    def _panel(self):
        self.client.force_login(
            get_user_model().objects.create_superuser('boss', 'boss@example.com', 'x-Pass-123')
        )
        return self.client.get(f'/dashboard/orders/{self.order.order_number}/')

    def test_the_order_page_lists_the_details_without_a_carrier(self):
        from core.models import StoreSettings

        StoreSettings.objects.update_or_create(pk=1, defaults={'country': 'ME'})
        self._set(shippo_api_key='', shippo_default_address={})
        page = self._panel()
        self.assertContains(page, 'data-customs-panel', count=1)
        self.assertContains(page, 'No HS code')

    def test_no_panel_inside_one_customs_area(self):
        self._set(shippo_default_address={**ORIGIN, 'country': 'AT', 'zip': '1010'})
        self.assertNotContains(self._panel(), 'data-customs-panel')

    def test_linda_reads_the_same(self):
        from plugins.installed.shipping.agent_tools import customs_details_tool

        out = customs_details_tool.invoke({'order_number': self.order.order_number}).output
        self.assertTrue(out['crosses_customs_border'])
        self.assertEqual(out['items'][0]['origin_country'], 'ME')
        self.assertEqual(out['destination'], ADDRESS['country'])


class WeightTests(SimpleTestCase):
    def test_the_lines_never_weigh_more_than_the_parcel(self):
        from plugins.installed.shipping.customs import _weights

        weights = _weights([{'weight_kg': Decimal('1')}, {'weight_kg': Decimal('0')}], Decimal('1'))
        self.assertLessEqual(sum(weights), Decimal('1.0000001'))
        self.assertGreater(weights[0], Decimal('0.98'))
        self.assertGreater(weights[1], 0)


class StoreOriginTests(TestCase):
    def test_a_store_that_never_set_its_country_has_no_origin(self):
        from core.models import StoreSettings
        from plugins.installed.shipping.customs import store_origin

        settings = StoreSettings.objects.first() or StoreSettings.objects.create(store_name='S')
        self.assertEqual(store_origin({}), {'country': ''})
        settings.country = 'ME'
        settings.save()
        self.assertEqual(store_origin({}), {'country': 'ME'})


class NoticeTests(LabelTestCase):
    def _block(self, country):
        from django.template import Context, Template

        return Template('{% load morph %}{% storefront_blocks "checkout_rates_extra" %}').render(
            Context({'address': {'country': country}})
        )

    def test_the_notice_is_off_then_shown_across_a_border_only(self):
        from plugins.models import PluginConfig

        self.assertNotIn('data-import-charges', self._block('DE'))
        row = PluginConfig.objects.get(plugin_name='shipping')
        row.config = {**row.config, 'import_charges_notice': True}
        row.save()
        self.assertIn('data-import-charges', self._block('DE'))
        self.assertNotIn('data-import-charges', self._block('ME'))
        row.config = {**row.config, 'import_charges_text': 'You pay <duty>.'}
        row.save()
        self.assertIn('You pay &lt;duty&gt;.', self._block('DE'))


class ShippingPageTests(LabelTestCase):
    """The Shipping page's box and customs fields."""

    FIELDS = {
        'kind': 'config',
        'shippo_default_address': '{"country": "ME", "zip": "85330"}',
        'default_parcel_length': '30',
        'default_parcel_width': '20',
        'default_parcel_height': '5.50',
        'customs_signer': 'Mara Signer',
        'customs_default_origin': 'ME',
        'customs_default_hs_code': '4901.99',
    }

    def _save(self, **values):
        from plugins.models import PluginConfig

        self.client.force_login(
            get_user_model().objects.create_superuser('boss', 'boss@example.com', 'x-Pass-123')
        )
        page = self.client.post(
            '/dashboard/shipping/zones/', {**self.FIELDS, **values}, follow=True
        )
        return page, PluginConfig.objects.get(plugin_name='shipping').config

    def test_they_are_saved_and_shown(self):
        page, config = self._save(import_charges_notice='on')
        self.assertEqual(config['default_parcel_height'], '5.5')
        self.assertEqual(config['customs_default_hs_code'], '490199')
        self.assertIs(config['import_charges_notice'], True)
        self.assertContains(page, '<option value="ME" selected>')

    def test_a_bad_value_saves_nothing(self):
        page, config = self._save(customs_default_hs_code='49', customs_signer='Someone Else')
        self.assertContains(page, 'An HS code is 6 to 12 digits')
        self.assertEqual(config['customs_signer'], 'Mara Signer')

    def test_half_a_box_is_refused(self):
        page, config = self._save(default_parcel_width='')
        self.assertContains(page, 'all three sides')
        self.assertNotIn('default_parcel_length', config)

    def test_linda_sets_the_defaults_and_never_the_signer(self):
        from plugins.config_schema import agent_writable
        from plugins.registry import app_registry

        schema = app_registry.get('shipping').get_config_schema()['properties']
        self.assertTrue(agent_writable('customs_default_origin', schema['customs_default_origin']))
        self.assertFalse(agent_writable('customs_signer', schema['customs_signer']))
