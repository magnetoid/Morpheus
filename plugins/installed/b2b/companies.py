"""Companies and the people who buy for them (``crm.Account``).

The dashboard's pages, the price lists and Linda's tools all write here.
"""

from __future__ import annotations

import re

from django.contrib.auth import get_user_model
from django.db import transaction


class CompanyError(ValueError):
    """A refusal, worded for the merchant."""


def split_emails(emails) -> list[str]:
    """Addresses from a typed line or a list, each once, in order."""
    text = emails if isinstance(emails, str) else ' '.join(str(e) for e in emails or ())
    return list(dict.fromkeys(e for e in re.split(r'[\s,;]+', text.lower()) if e))


def find(name: str):
    from plugins.installed.crm.models import Account

    return Account.objects.filter(name__iexact=(name or '').strip()).first()


@transaction.atomic
def save_company(name: str, emails=()):
    """``(company, emails nobody has an account under)``. Made when no company has
    that name; the people already in it stay."""
    from plugins.installed.crm.models import Account

    name = (name or '').strip()
    if not name:
        raise CompanyError('Enter the company’s name.')
    company = find(name) or Account.objects.create(name=name[:200])
    return company, add_people(company, emails)


def add_people(company, emails) -> list[str]:
    """Add the customers with these emails; returns the emails without an account."""
    unknown = []
    for email in split_emails(emails):
        person = get_user_model().objects.filter(email__iexact=email).first()
        if person is None:
            unknown.append(email)
        else:
            company.customers.add(person)
    return unknown


def remove_people(company, emails) -> int:
    """Take people off the company: its prices and its credit stop for them."""
    wanted = set(split_emails(emails))
    people = [p for p in company.customers.all() if p.email.lower() in wanted]
    company.customers.remove(*people)
    return len(people)
