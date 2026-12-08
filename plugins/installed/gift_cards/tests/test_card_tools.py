"""Linda issues and switches gift cards (v0.211.0)."""

from __future__ import annotations

from unittest import mock

from django.test import TestCase

from morpheus.core import ToolError
from plugins.installed.gift_cards import agent_tools as t
from plugins.installed.gift_cards.models import GiftCard


class GiftCardToolTests(TestCase):
    def test_issue_uses_the_stores_currency_and_expiry(self):
        with mock.patch('core.pricing.store_currency', return_value='EUR'):
            t.issue_gift_card_tool.handler(amount=20, expires_on='2030-01-02')
        card = GiftCard.objects.get()
        self.assertEqual(str(card.balance.currency), 'EUR')
        self.assertEqual(card.expires_at.year, 2030)

    def test_bad_values_issue_nothing(self):
        for bad in ({'amount': 0}, {'amount': -5}, {'amount': 5, 'expires_on': 'soon'}):
            with self.assertRaises(ToolError, msg=bad):
                t.issue_gift_card_tool.handler(**bad)
        self.assertFalse(GiftCard.objects.exists())

    def test_set_active(self):
        t.issue_gift_card_tool.handler(amount=20)
        card = GiftCard.objects.get()
        for active, state in ((False, 'disabled'), (True, 'active')):
            t.set_gift_card_active_tool.handler(code=card.code, active=active)
            card.refresh_from_db()
            self.assertEqual(card.state, state)
