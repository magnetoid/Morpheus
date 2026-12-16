"""A quote: agreed prices a customer accepts as an order.

Staff write a draft, send it (which locks it and emails the link) and may reopen it.
The customer accepts or declines at ``/quotes/<token>/``. Accepting places the order at
the quoted amounts and leads to the order's payment link.
"""

from __future__ import annotations

import secrets
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone
from djmoney.money import Money

#: A sent quote the customer can still answer. 'viewed' is from before v0.223.0.
OPEN = ('sent', 'viewed')
_CENT = Decimal('0.01')
_MAX_AMOUNT = Decimal(10) ** 10
_MAX_QUANTITY = 100_000


class QuoteError(ValueError):
    """A refusal, worded for whoever asked."""


def enabled() -> bool:
    from plugins.registry import app_registry

    return app_registry.is_active('b2b') and bool(
        app_registry.get('b2b').get_config_value('quotes_enabled', False)
    )


def read_amount(raw, what: str) -> Decimal:
    """A typed amount of 0 or more; blank is 0."""
    try:
        amount = Decimal(str(raw if raw not in (None, '') else 0).strip())
    except (InvalidOperation, ValueError):
        amount = None
    if amount is None or not amount.is_finite() or not 0 <= amount < _MAX_AMOUNT:
        raise QuoteError(f'Enter a valid {what}.')
    return amount.quantize(_CENT)


def _draft(quote):
    """The quote as stored, locked inside the caller's transaction, or a refusal."""
    quote = type(quote).objects.select_for_update().get(pk=quote.pk)
    if quote.state != 'draft':
        raise QuoteError('This quote was sent. Reopen it to change it.')
    return quote


def _contact(email: str):
    return get_user_model().objects.filter(email__iexact=email).first() if email else None


@transaction.atomic
def create_quote(*, company: str = '', email: str = '', owner=None):
    """An empty draft in the store's currency."""
    from core.pricing import store_currency
    from plugins.installed.b2b import companies
    from plugins.installed.b2b.models import Quote

    nothing = Money(0, store_currency())
    quote = Quote.objects.create(
        owner=owner,
        subtotal=nothing,
        discount_total=nothing,
        tax_total=nothing,
        total=nothing,
    )
    account = companies.save_company(company)[0] if (company or '').strip() else None
    return update(quote, email=email, account=account)


@transaction.atomic
def update(quote, **fields):
    """Change a draft's details. Keys: account, email, country, state, shipping,
    discount, valid_until, note, internal_note; one left out stays as it is."""
    quote = _draft(quote)
    if 'account' in fields:
        quote.account = fields['account']
    if 'email' in fields:
        quote.contact_email = _read_email(fields['email'])
        quote.contact = _contact(quote.contact_email)
    if 'country' in fields or 'state' in fields:
        quote.destination = _destination(quote.destination, fields)
    if 'shipping' in fields:
        quote.shipping_amount = read_amount(fields['shipping'], 'shipping amount')
    if 'discount' in fields:
        discount = read_amount(fields['discount'], 'discount')
        if discount > quote.subtotal.amount:
            raise QuoteError('The discount is more than the lines add up to. Add the lines first.')
        quote.discount_total = Money(discount, quote.subtotal.currency)
    if 'valid_until' in fields:
        quote.valid_until = _read_day(fields['valid_until'])
    for key, column in (('note', 'note_to_customer'), ('internal_note', 'internal_note')):
        if key in fields:
            setattr(quote, column, (fields[key] or '').strip()[:5000])
    return _recalc(quote)


def _read_email(raw) -> str:
    email = (raw or '').strip()
    if email:
        try:
            validate_email(email)
        except ValidationError:
            raise QuoteError('Enter a valid email address.') from None
    return email


def _destination(place, fields) -> dict:
    from core.utils.countries import country_choices, normalise_country

    place = dict(place or {})
    if 'country' in fields:
        code = normalise_country(fields['country'])
        if fields['country'] and code not in dict(country_choices('en')):
            raise QuoteError('Choose a country.')
        place['country'] = code
    if 'state' in fields:
        place['state'] = (fields['state'] or '').strip()[:100]
    return place


def _read_day(raw):
    if raw in (None, '') or isinstance(raw, date):
        return raw or None
    try:
        return date.fromisoformat(str(raw).strip())
    except ValueError:
        raise QuoteError('Enter the date as YYYY-MM-DD.') from None


@transaction.atomic
def add_line(quote, *, sku: str = '', description: str = '', price=None, quantity=1):
    """Add a product by SKU (its price: what this customer pays in the shop, unless one
    is given) or a line of words at a given price."""
    from plugins.installed.b2b.models import QuoteLine

    quote = _draft(quote)
    currency = str(quote.subtotal.currency)
    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        quantity = 0
    if not 1 <= quantity <= _MAX_QUANTITY:
        raise QuoteError('Enter a quantity of 1 or more.')
    description = (description or '').strip()
    product = edition = None
    if (sku or '').strip():
        product, edition = _product(sku)
        description = description or product.name + (f' — {edition.name}' if edition else '')
    if not description:
        raise QuoteError('Enter a SKU or a description.')
    if price in (None, ''):
        amount = _shop_amount(quote, product, edition, currency)
    else:
        amount = read_amount(price, 'price')
    unit = Money(amount, currency)
    if amount * quantity >= _MAX_AMOUNT:
        raise QuoteError('That makes the quote larger than an order can be.')
    QuoteLine.objects.create(
        quote=quote,
        product=product,
        variant=edition,
        description=description[:240],
        quantity=quantity,
        unit_price=unit,
        line_total=unit * quantity,
    )
    return _recalc(quote)


def _product(sku: str):
    from plugins.installed.b2b import price_lists

    try:
        product, edition = price_lists.find_sku(sku)
    except price_lists.PriceListError as e:
        raise QuoteError(str(e)) from e
    if product.product_type == 'service':
        raise QuoteError(f'{product.name} is booked on its own page, not sold on a quote.')
    if edition is None and product.product_type == 'variable':
        raise QuoteError(f'{product.name} comes in several editions: use the SKU of the edition.')
    return product, edition


def _shop_amount(quote, product, edition, currency: str) -> Decimal:
    if product is None:
        raise QuoteError('Enter a price.')
    from plugins.installed.catalog.shopper_price import shopper_price

    price = shopper_price(product, variant=edition, customer=quote.contact)
    if price is None or str(price.currency) != currency:
        raise QuoteError(f'{product.name} is not priced in {currency}: enter its price.')
    return price.amount


@transaction.atomic
def remove_line(quote, line_id):
    quote = _draft(quote)
    quote.lines.filter(pk=line_id).delete()
    return _recalc(quote)


def _recalc(quote):
    """Total a draft: lines, less the discount, plus shipping, plus the tax checkout
    would charge for where it goes."""
    from core.hooks import MorpheusEvents, hook_registry

    currency = str(quote.subtotal.currency)
    lines = list(quote.lines.select_related('product', 'variant'))
    subtotal = sum((line.line_total.amount for line in lines), Decimal('0'))
    discount = min(Decimal(quote.discount_total.amount), subtotal)
    shipping = quote.shipping_amount or Decimal('0')
    answer = hook_registry.filter(
        MorpheusEvents.ORDER_TAX_QUOTE,
        None,
        lines=lines,
        address=quote.destination or {},
        discount=Money(discount, currency),
        shipping=Money(shipping, currency),
        raise_errors=True,
    )
    answer = answer if isinstance(answer, dict) else {}
    tax = Decimal(str(getattr(answer.get('tax'), 'amount', 0) or 0)).quantize(_CENT)
    total = subtotal - discount + shipping + tax
    if total >= _MAX_AMOUNT:
        raise QuoteError('That makes the quote larger than an order can be.')
    quote.subtotal = Money(subtotal, currency)
    quote.discount_total = Money(discount, currency)
    quote.tax_total = Money(tax, currency)
    quote.total = Money(total, currency)
    quote.tax_detail = {
        key: [
            {'label': str(row['label']), 'amount': str(row['amount'])} for row in answer[key] or []
        ]
        for key in ('tax_lines', 'tax_included')
        if answer.get(key)
    }
    quote.save()
    return quote


def quote_url(quote) -> str:
    from core.utils.site import site_base_url

    return f'{site_base_url().rstrip("/")}/quotes/{quote.token}/' if quote.token else ''


@transaction.atomic
def send(quote):
    """Lock the quote and email its link. An open one is emailed again as it is."""
    if not enabled():
        raise QuoteError('Quotes are switched off in the B2B settings.')
    quote = type(quote).objects.select_for_update().get(pk=quote.pk)
    if quote.state in OPEN and not is_expired(quote):
        return _email(quote)
    quote = _recalc(_draft(quote))  # today's tax
    if not quote.lines.exists():
        raise QuoteError('Add at least one line first.')
    if not quote.contact_email:
        raise QuoteError("Add the customer's email address first.")
    if not (quote.destination or {}).get('country'):
        raise QuoteError('Choose the country it goes to first.')
    if quote.total.amount <= 0:
        raise QuoteError('This quote has nothing to pay.')
    today = timezone.localdate()
    if quote.valid_until is None:
        quote.valid_until = today + timedelta(days=_valid_days())
    if quote.valid_until < today:
        raise QuoteError('Its last day has passed. Choose a later one.')
    quote.token = quote.token or secrets.token_urlsafe(32)
    quote.state, quote.sent_at = 'sent', timezone.now()
    quote.save()
    return _email(quote)


def _valid_days() -> int:
    from plugins.registry import app_registry

    try:
        days = int(app_registry.get('b2b').get_config_value('quote_valid_days', 30))
    except (TypeError, ValueError):
        days = 30
    return min(max(days, 1), 365)


def _email(quote):
    from core.emails.handlers import send_templated_email

    send_templated_email(
        'b2b_quote',
        to=quote.contact_email,
        subject=f'Your quote {quote.quote_number}',
        ctx={'quote': quote, 'lines': list(quote.lines.all()), 'quote_url': quote_url(quote)},
    )
    return quote


@transaction.atomic
def reopen(quote):
    """Back to a draft: the customer's link says it is being changed until it is sent again."""
    quote = type(quote).objects.select_for_update().get(pk=quote.pk)
    if quote.state == 'converted':
        raise QuoteError('This quote became an order, so it stays as it is.')
    if quote.state != 'draft':
        if quote.valid_until and quote.valid_until < timezone.localdate():
            quote.valid_until = None
        quote.state = 'draft'
        quote.save(update_fields=['state', 'valid_until', 'updated_at'])
    return quote


def is_expired(quote) -> bool:
    return quote.state == 'expired' or (
        quote.state in OPEN
        and quote.valid_until is not None
        and quote.valid_until < timezone.localdate()
    )


def expire_due() -> int:
    """Mark the open quotes whose last day has passed, so a list shows them as they are."""
    from plugins.installed.b2b.models import Quote

    return Quote.objects.filter(state__in=OPEN, valid_until__lt=timezone.localdate()).update(
        state='expired', updated_at=timezone.now()
    )


def _answerable(quote):
    """The quote as stored, locked, when the customer may answer it."""
    quote = type(quote).objects.select_for_update().get(pk=quote.pk)
    if not enabled() or quote.state not in OPEN:
        raise QuoteError('This quote can no longer be answered. Please ask us for a new one.')
    if is_expired(quote):
        raise QuoteError('This quote has expired. Please ask us for a new one.')
    return quote


@transaction.atomic
def decline(quote):
    quote = _answerable(quote)
    quote.state = 'rejected'
    quote.save(update_fields=['state', 'updated_at'])
    return quote


def version(quote) -> str:
    """Names the quote as it was sent: a changed one is sent again, whatever it totals."""
    return f'{quote.total.amount}@{quote.sent_at.isoformat() if quote.sent_at else ""}'


def accept(quote, *, seen: str, address: dict, user=None):
    """Place the quoted order and email its payment link. Returns the order; a second
    click returns the same one. ``seen`` is the ``version`` on the customer's page."""
    from plugins.installed.payments import pay_link

    order, placed = _accept(quote, seen, address, user)
    if placed:
        pay_link.send(order)
    return order


@transaction.atomic
def _accept(quote, seen: str, address: dict, user):
    from core.sale_countries import CountryNeeded, NotSoldInCountry
    from plugins.installed.orders.placement import Line, place_order

    stored = type(quote).objects.select_for_update().get(pk=quote.pk)
    if stored.state == 'converted' and stored.converted_order_id:
        return stored.converted_order, False
    quote = _answerable(quote)
    if seen != version(quote):
        raise QuoteError('This quote was changed. Read it again before you accept it.')
    address = {**address, **(quote.destination or {})}
    try:
        order = place_order(
            customer=_buyer(quote, user),
            email=quote.contact_email,
            lines=[
                Line(
                    product=line.product,
                    variant=line.variant,
                    product_name=line.description,
                    sku=getattr(line.variant or line.product, 'sku', '') or '',
                    unit_price=line.unit_price,
                    quantity=line.quantity,
                )
                for line in quote.lines.select_related('product', 'variant')
            ],
            subtotal=quote.subtotal,
            tax_total=quote.tax_total,
            shipping_total=Money(quote.shipping_amount or 0, quote.subtotal.currency),
            discount_total=quote.discount_total,
            total=quote.total,
            shipping_address=address,
            billing_address=address,
            source='quote',
            metadata={**(quote.tax_detail or {}), 'quote': quote.quote_number},
        )
    except (NotSoldInCountry, CountryNeeded) as e:
        raise QuoteError(str(e)) from e
    except Exception as e:
        if type(e).__name__ == 'InsufficientStockError':
            raise QuoteError(
                'Some of this is out of stock right now. Please contact us about your quote.'
            ) from e
        raise
    quote.state, quote.accepted_at, quote.converted_order = 'converted', timezone.now(), order
    quote.save(update_fields=['state', 'accepted_at', 'converted_order', 'updated_at'])
    return order, True


def _buyer(quote, user):
    """The account the order goes to: one that confirmed the quote's email address.
    Anyone can sign up under an address, and the order shows theirs."""
    from core.auth import verified

    email = quote.contact_email.lower()
    for person in (user, _contact(email)):
        if (getattr(person, 'email', '') or '').lower() == email and verified.is_verified(person):
            return person
    return None
