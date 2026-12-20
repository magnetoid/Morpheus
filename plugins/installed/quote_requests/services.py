"""A visitor's request for a quote, turned into a draft quote (v0.228.0).

One transaction stores the request, makes its draft quote through b2b (one line for the
product at 0: the merchant prices it) and notes the person as a lead. After it commits,
the store and the visitor are emailed and QUOTE_REQUESTED fires.
"""

from __future__ import annotations

import logging

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils.translation import gettext as _

from core.hooks import MorpheusEvents, hook_registry

logger = logging.getLogger(__name__)

USES = ('home', 'clinic', 'resale')
MAX_QUANTITY = 50


class RequestError(ValueError):
    """A visitor-facing reason the request was not taken."""


def clean(data) -> dict:
    """The visitor's answers, checked; raises RequestError with the first problem."""
    from core.utils.countries import country_choices, normalise_country

    name = (data.get('name') or '').strip()[:200]
    if not name:
        raise RequestError(_('Enter your name.'))
    email = (data.get('email') or '').strip()[:254]
    try:
        validate_email(email)
    except ValidationError:
        raise RequestError(_('Enter a valid email address.')) from None
    use = data.get('use') or ''
    if use not in USES:
        raise RequestError(_('Choose what the chamber is for.'))
    country = normalise_country(data.get('country') or '')
    if country not in dict(country_choices('en')):
        raise RequestError(_('Choose a country.'))
    try:
        quantity = int(data.get('quantity') or 1)
    except (TypeError, ValueError):
        quantity = 0
    if not 1 <= quantity <= MAX_QUANTITY:
        raise RequestError(_('Enter a quantity from 1 to %(max)s.') % {'max': MAX_QUANTITY})
    return {
        'name': name,
        'email': email,
        'phone': (data.get('phone') or '').strip()[:40],
        'use': use,
        'country': country,
        'quantity': quantity,
        'message': (data.get('message') or '').strip()[:5000],
    }


def request_quote(*, product, answers: dict, page_url: str = '', request=None):
    """Store the request and its draft quote; email and announce it after commit."""
    from plugins.installed.b2b import quotes
    from plugins.installed.quote_requests.models import QuoteRequest

    with transaction.atomic():
        req = QuoteRequest.objects.create(product=product, page_url=page_url[:500], **answers)
        quote = quotes.create_quote(email=answers['email'])
        uses = dict(QuoteRequest.USE_CHOICES)
        note = '\n'.join(
            part
            for part in (
                f'Asked for by {answers["name"]}'
                + (f', {answers["phone"]}' if answers['phone'] else ''),
                f'For: {uses[answers["use"]]}',
                answers['message'],
            )
            if part
        )
        quote = quotes.update(quote, country=answers['country'], internal_note=note)
        # A variable product's own SKU names no edition, and the form asks for none.
        if product.sku and product.product_type != 'variable':
            quote = quotes.add_line(quote, sku=product.sku, price=0, quantity=answers['quantity'])
        else:
            quote = quotes.add_line(
                quote, description=product.name, price=0, quantity=answers['quantity']
            )
        req.quote = quote
        req.lead_id = _lead(answers)
        req.save(update_fields=['quote', 'lead_id'])
    transaction.on_commit(lambda: _after(req, request))
    return req


def _lead(answers: dict) -> str:
    """Note the person in Contacts, with the message on their timeline."""
    from plugins.installed.crm.services import log_interaction, upsert_lead

    first, _sep, last = answers['name'].partition(' ')
    lead = upsert_lead(
        email=answers['email'],
        first_name=first,
        last_name=last,
        phone=answers['phone'],
        source='storefront',
    )
    log_interaction(
        subject=lead,
        kind='note',
        direction='inbound',
        summary='Quote request',
        body=answers['message'],
        actor_name='storefront',
    )
    return str(lead.pk)


def _after(req, request) -> None:
    from core.emails.handlers import send_templated_email
    from core.utils.site import site_base_url, store_contact_email

    ctx = {
        'req': req,
        'product': req.product,
        'quote': req.quote,
        'quote_admin_url': site_base_url().rstrip('/') + f'/dashboard/b2b/quotes/{req.quote_id}/',
    }
    staff = store_contact_email()
    try:
        if staff:
            send_templated_email(
                'quote_request_staff',
                to=staff,
                subject=f'Quote request: {req.product.name if req.product else req.name}',
                ctx=ctx,
            )
        send_templated_email(
            'quote_request_received', to=req.email, subject=_('We have your request'), ctx=ctx
        )
    except Exception:  # noqa: BLE001 — the request is stored; mail must not lose it
        logger.exception('quote request %s: could not send its emails', req.pk)
    product = req.product
    hook_registry.fire(
        MorpheusEvents.QUOTE_REQUESTED,
        kind='quote',
        reference=str(req.pk),
        value=None,
        items=[
            {
                'id': str(product.pk) if product else '',
                'name': product.name if product else '',
                'category': getattr(getattr(product, 'category', None), 'name', '') or '',
                'price': None,
                'quantity': req.quantity,
            }
        ],
        product=product,
        customer=None,
        customer_email=req.email,
        request=request,
        quote_request=req,
    )
