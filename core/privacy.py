"""Whose rows are these? The one rule a data export and an erasure go by.

Rows linked to the account are always the person's. Rows that only carry an email
address (a newsletter sign-up, a quote request, a guest's booking) are theirs once they
have shown the address is theirs: signing up proves nothing about it, so without this
anyone could register with another person's address and download, or delete, what the
store keeps under it.
"""

from __future__ import annotations

from email.utils import getaddresses

from django.db.models import Q


def owned_email(customer) -> str:
    """The account's address, lowercased, when its owner confirmed it; else ''."""
    from core.auth.verified import is_verified

    if customer is None or not is_verified(customer):
        return ''
    return (customer.email or '').strip().lower()


def theirs(
    queryset, customer, *, account: str = 'customer', email: str = '', link_proves: bool = True
):
    """``queryset`` narrowed to the person's rows.

    ``account`` names the link to the account ('' when the model has none) and ``email``
    the address column. A row linked to another account is never theirs by its address.
    ``link_proves=False`` is for a link the store itself made by looking the address up
    (a CRM lead, an email, a quote): it says no more than the address does.
    """
    wanted = Q(pk__in=[])
    address = owned_email(customer) if email or not link_proves else ''
    if account and (link_proves or address):
        wanted |= Q(**{account: customer})
    if email and address:
        by_address = Q(**{f'{email}__iexact': address})
        if account:
            by_address &= Q(**{f'{account}__isnull': True})
        wanted |= by_address
    return queryset.filter(wanted)


def names_address(header: str, address: str) -> bool:
    """Whether a mail header ('Ann <ann@x.test>, bob@x.test') names exactly ``address``."""
    return bool(address) and address in {a.lower() for _name, a in getaddresses([header or ''])}
