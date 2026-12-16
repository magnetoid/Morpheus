"""An agent's checkout offers the store's delivery choices and charges the chosen one."""

from __future__ import annotations

from unittest import mock

from djmoney.money import Money

from plugins.installed.agentic_checkout.tests.test_acp_complete import (
    _OK,
    _REDEEM,
    _CompleteTestBase,
)
from plugins.installed.orders.models import Order
from plugins.installed.shipping.models import ShippingRate, ShippingZone


class AcpDeliveryTests(_CompleteTestBase):
    def setUp(self):
        super().setUp()
        self.zone = ShippingZone.objects.create(name='US', countries=['US'])
        self.post, self.courier = (
            ShippingRate.objects.create(
                zone=self.zone,
                name=name,
                computation='flat',
                flat_amount=Money(price, 'USD'),
                priority=order,
            )
            for order, (name, price) in enumerate((('Post', 5), ('Courier', 12)))
        )

    @staticmethod
    def _total(session, kind):
        return next(row['amount'] for row in session['totals'] if row['type'] == kind)

    def _chosen(self, session):
        return [o['option_id'] for o in session['selected_fulfillment_options']]

    def _select(self, sid, option_id):
        choice = {'type': 'shipping', 'option_id': option_id, 'item_ids': []}
        return self._post(
            f'/acp/checkout_sessions/{sid}', {'selected_fulfillment_options': [choice]}
        ).json()

    def test_a_session_lists_the_choices_and_prices_the_first(self):
        session = self._create_session().json()
        options = session['fulfillment_options']
        self.assertEqual([o['title'] for o in options], ['Post', 'Courier'])
        self.assertEqual([self._total(o, 'total') for o in options], [500, 1200])
        self.assertEqual(self._chosen(session), [str(self.post.pk)])
        self.assertEqual(self._total(session, 'total'), 4500)

    def test_the_agents_choice_is_the_one_charged(self):
        sid = self._create_session().json()['id']
        session = self._select(sid, str(self.courier.pk))
        self.assertEqual(self._chosen(session), [str(self.courier.pk)])
        self.assertEqual(self._total(session, 'total'), 5200)
        with mock.patch(_REDEEM, return_value=_OK):
            self.assertEqual(self._complete(sid).status_code, 200)
        self.assertEqual(Order.objects.get().shipping_total.amount, 12)

    def test_a_choice_the_store_does_not_offer_changes_nothing(self):
        sid = self._create_session().json()['id']
        session = self._select(sid, 'standard')
        self.assertEqual(self._chosen(session), [str(self.post.pk)])
        self.assertIn('invalid', self._error_codes(session))

    def test_a_choice_that_is_gone_is_never_charged_unseen(self):
        sid = self._create_session().json()['id']
        self._select(sid, str(self.courier.pk))
        self.courier.delete()
        with mock.patch(_REDEEM, return_value=_OK) as redeem:
            self.assertEqual(self._complete(sid).status_code, 422)
        redeem.assert_not_called()
        self.assertEqual(Order.objects.count(), 0)

    def test_an_address_nobody_can_price_is_not_ready(self):
        sid = self._create_session().json()['id']
        session = self._post(
            f'/acp/checkout_sessions/{sid}',
            {'fulfillment_details': {'address': {'line_one': '1 Main', 'country': 'Somewhere'}}},
        ).json()
        self.assertEqual(session['status'], 'not_ready_for_payment')
        self.assertEqual(session['fulfillment_options'], [])
        with mock.patch(_REDEEM, return_value=_OK) as redeem:
            self.assertEqual(self._complete(sid).status_code, 422)
        redeem.assert_not_called()

    def test_without_rates_delivery_stays_free(self):
        self.zone.delete()
        session = self._create_session().json()
        self.assertEqual(session['status'], 'ready_for_payment')
        self.assertEqual(self._total(session, 'total'), 4000)
