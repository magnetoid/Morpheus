"""Writing a price list: the dashboard page and Linda's tools both come here."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.db import transaction


class PriceListError(ValueError):
    """A refusal, worded for the merchant."""


def find_sku(sku: str):
    """``(product, edition or None)`` for a SKU. A product's own SKU means every
    edition of it, and so does its one default edition, which only counts stock."""
    from plugins.installed.catalog.models import Product, ProductVariant
    from plugins.installed.catalog.variants import has_only_default_variant

    sku = (sku or '').strip()
    if not sku:
        raise PriceListError('Enter a SKU.')
    product = Product.objects.filter(sku=sku).first()
    if product is not None:
        return product, None
    edition = ProductVariant.objects.filter(sku=sku).select_related('product').first()
    if edition is None:
        raise PriceListError(f'No product has the SKU “{sku}”.')
    product = edition.product
    if has_only_default_variant(product, list(product.variants.all())):
        return product, None
    return product, edition


def read_price(raw) -> Decimal:
    try:
        amount = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        amount = None
    if amount is None or not amount.is_finite() or not 0 < amount < 10**10:
        raise PriceListError('Enter a price above 0.')
    return amount.quantize(Decimal('0.01'))


@transaction.atomic
def set_price(price_list, product, edition, amount: Decimal):
    """Give ``product`` (or one edition) this price, in the currency it is sold in.
    A price already on the list is replaced."""
    from djmoney.money import Money

    from plugins.installed.b2b.models import PriceList, PriceListItem

    if amount <= 0:
        raise PriceListError('Enter a price above 0.')
    # The database lets two rows without an edition stand side by side, so the list
    # is locked while its old rows go.
    PriceList.objects.select_for_update().get(pk=price_list.pk)
    PriceListItem.objects.filter(price_list=price_list, product=product, variant=edition).delete()
    return PriceListItem.objects.create(
        price_list=price_list,
        product=product,
        variant=edition,
        price=Money(amount, shop_price(product, edition).currency),
    )


def shop_price(product, edition):
    """The public price the list's price stands in for."""
    return edition.effective_price if edition is not None else product.display_price


@transaction.atomic
def add_company(price_list, name: str, emails=()):
    """Put a company on the list, with the customers who buy for it.

    Returns ``(company, emails nobody has an account under)``. The company is made
    when no one of that name exists; people already in it stay.
    """
    from plugins.installed.crm.models import Account

    name = (name or '').strip()
    if not name:
        raise PriceListError('Enter the company’s name.')
    company = Account.objects.filter(name__iexact=name).first()
    if company is None:
        company = Account.objects.create(name=name[:200])
    unknown = []
    for email in split_emails(emails):
        person = get_user_model().objects.filter(email__iexact=email).first()
        if person is None:
            unknown.append(email)
        else:
            company.customers.add(person)
    price_list.accounts.add(company)
    return company, unknown


def split_emails(emails) -> list[str]:
    """Addresses from a typed line or a list, each once, in order."""
    text = emails if isinstance(emails, str) else ' '.join(str(e) for e in emails or ())
    return list(dict.fromkeys(e for e in re.split(r'[\s,;]+', text.lower()) if e))
