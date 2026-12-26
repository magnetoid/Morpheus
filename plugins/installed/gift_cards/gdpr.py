"""gift_cards' slice of the GDPR export and erasure."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'GiftCard'}


def _cards(customer):
    from plugins.installed.gift_cards.models import GiftCard  # noqa: PLC0415

    return theirs(
        GiftCard.objects.all(), customer, account='issued_to_customer', email='issued_to_email'
    )


def on_customer_export(value, customer=None, **kwargs):
    value['gift_cards.json'] = [
        {
            # A code is money: the file names the card, it does not carry it.
            'code_ends_with': card.code[-4:],
            'state': card.state,
            'balance': str(card.balance),
            'email': card.issued_to_email,
            'created_at': card.created_at,
        }
        for card in _cards(customer)
    ]
    return value


def on_customer_anonymise(customer=None, **kwargs):
    """The card keeps working for whoever holds its code."""
    _cards(customer).update(issued_to_email='', issued_to_customer=None, note='')
