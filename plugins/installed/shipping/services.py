"""Shipping services — quote rates for a cart given an address."""

from __future__ import annotations

import logging
from decimal import Decimal

from djmoney.money import Money

from core.utils.countries import normalise_country

logger = logging.getLogger('morpheus.shipping')

# 6 x 4 x 2 in: what EasyPost is asked about when neither a product nor the store says.
_EASYPOST_BOX_CM = (Decimal('15.24'), Decimal('10.16'), Decimal('5.08'))


def _matching_zones(country: str, region: str = ''):
    from plugins.installed.shipping.models import ShippingZone  # noqa: PLC0415

    # 'United Kingdom' → 'GB'. A name nobody can read is no country: its first two
    # letters used to count, so 'Germany' was priced as Georgia.
    country = normalise_country(country)
    matches = []
    for zone in ShippingZone.objects.all():
        if zone.matches(country, region):
            matches.append(zone)
    if matches:
        # Specific (regioned) > country-only > catch-all > default
        matches.sort(
            key=lambda z: (
                -len(z.regions),
                -len(z.countries),
                0 if z.is_default else 1,
            )
        )
    else:
        matches = list(ShippingZone.objects.filter(is_default=True))
    return matches


def _quote_one(rate, *, subtotal: Money, total_weight_kg: Decimal = Decimal('0')) -> Money | None:  # noqa: PLR0911
    if not rate.is_active:
        return None
    if rate.computation == 'flat':
        return rate.flat_amount
    if rate.computation == 'free_over':
        if rate.free_threshold and subtotal.amount >= rate.free_threshold.amount:
            return Money(Decimal('0'), str(subtotal.currency))
        return rate.flat_amount
    if rate.computation == 'pickup':
        # Collected by the customer: its fee, or nothing.
        return rate.flat_amount or Money(Decimal('0'), str(subtotal.currency))
    if rate.computation == 'order_total_tier':
        return _tier_amount(rate.tiers, Decimal(subtotal.amount), str(subtotal.currency))
    if rate.computation == 'weight_tier':
        return _tier_amount(rate.tiers, total_weight_kg, str(subtotal.currency))
    if rate.computation.startswith('carrier_'):
        quoted = _carrier_quote(rate, subtotal=subtotal, total_weight_kg=total_weight_kg)
        # The merchant's own price, if any, while the carrier gives none.
        return quoted if quoted is not None else rate.flat_amount
    return None


def _tier_amount(tiers: list, value: Decimal, currency: str) -> Money | None:
    """Walk tiers (sorted ascending by threshold) and return the matching amount."""
    chosen = None
    for tier in sorted(tiers, key=lambda t: Decimal(str(t.get('threshold', 0)))):
        if value >= Decimal(str(tier.get('threshold', 0))):
            chosen = tier
    if not chosen:
        return None
    return Money(Decimal(str(chosen.get('amount', 0))), currency)


def _carrier_quote(rate, *, subtotal: Money, total_weight_kg: Decimal):
    """Carrier-API quote. Routes by rate.computation:

      * carrier_shippo   → Shippo (https://goshippo.com)
      * carrier_easypost → EasyPost (https://easypost.com)
      * any other        → no quote (returns None)

    All adapters fail-soft — missing API key, network error, malformed
    response → log + return None. The caller treats no-quote as "this
    rate is unavailable for this cart" and skips it.

    Carrier credentials come from the shipping plugin's config:
      shipping.config:
        shippo_api_key, shippo_default_address (origin),
        easypost_api_key, easypost_default_address.
    """
    if rate.computation == 'carrier_shippo':
        return _shippo_quote(rate, subtotal=subtotal, total_weight_kg=total_weight_kg)
    if rate.computation == 'carrier_easypost':
        return _easypost_quote(rate, subtotal=subtotal, total_weight_kg=total_weight_kg)
    if rate.computation == 'carrier_bookvault':
        return _bookvault_quote(rate, subtotal=subtotal, total_weight_kg=total_weight_kg)
    logger.debug('shipping: unknown carrier rule %s', rate.computation)
    return None


def _shipping_config() -> dict:
    """Resolve the shipping plugin's PluginConfig.config, fail-soft."""
    try:
        from plugins.models import PluginConfig  # noqa: PLC0415

        cfg = PluginConfig.objects.filter(plugin_name='shipping').first()
        return dict(cfg.config or {}) if cfg else {}
    except Exception:  # noqa: BLE001
        return {}


# How long a carrier's answer stands: the checkout shows a price, adds it to the total
# and places the order on it, each asking again. A carrier that gave none is left
# alone for a minute, so one that is down does not hold up every page.
QUOTE_TTL_S = 3600
QUOTE_RETRY_S = 60
_NO_ANSWER = 'none'
#: What a quote depends on in an address: the checkout steps and the order write the
#: rest (name, phone) differently, and they must all find one answer.
_QUOTED = ('street1', 'city', 'state', 'zip', 'country')


def _question(asked: dict) -> dict:
    """``asked`` with the buyer's address as a wallet first gives it: no street, and the
    short form of a British or Canadian postcode. The full address comes only once the
    shopper has confirmed the price, and must find that same price."""
    field = 'address_to' if 'address_to' in asked else 'to_address'
    place = {key: value for key, value in asked[field].items() if key != 'street1'}
    postcode = place['zip'].replace(' ', '').upper()
    if place['country'] == 'GB' and len(postcode) >= 5:
        postcode = postcode[:-3]
    elif place['country'] == 'CA':
        postcode = postcode[:3]
    return {**asked, field: {**place, 'zip': postcode}}


def _quote_places(rate, provider: str, cfg: dict) -> tuple[dict, dict] | None:
    """Origin and destination for a live quote, or None while either has no postcode."""
    from plugins.installed.shipping.labels import _origin, carrier_address  # noqa: PLC0415

    out = []
    for raw, name in (
        (_origin(cfg, provider), 'Warehouse'),
        (getattr(rate, '_address', None), 'Customer'),
    ):
        full = carrier_address(raw if isinstance(raw, dict) else {}, fallback_name=name)
        if not (full['country'] and full['zip']):
            logger.debug('%s: no quote without a country and postcode (%s)', provider, name)
            return None
        out.append({'name': name, **{key: full[key] for key in _QUOTED}})
    return out[0], out[1]


def _cached_quote(provider: str, asked: dict, ask):
    """``ask()``'s ``(amount, currency)`` for this exact question, or None."""
    import hashlib  # noqa: PLC0415
    import json  # noqa: PLC0415

    from django.core.cache import cache  # noqa: PLC0415

    question = json.dumps(_question(asked), sort_keys=True)
    key = f'shipping:quote:{provider}:{hashlib.sha256(question.encode()).hexdigest()}'
    down = f'shipping:quote:{provider}:down'
    found = cache.get(key)
    if found is None:
        if cache.get(down):
            return None
        try:
            found = ask()
        except Exception as e:  # noqa: BLE001 — a quote never breaks the checkout
            logger.warning('%s: quote failed: %s', provider, e)
            found = None
            # No answer at all (not a refusal of this address): leave it alone for
            # every buyer, or each would wait for the timeout.
            if isinstance(e, OSError) and getattr(e, 'response', None) is None:
                cache.set(down, 1, QUOTE_RETRY_S)
                return None
        cache.set(key, found or _NO_ANSWER, QUOTE_TTL_S if found else QUOTE_RETRY_S)
    return None if not found or found == _NO_ANSWER else found


def _in_cart_currency(quoted, currency: str) -> Money | None:
    """A carrier's price in the cart's currency; without an exchange rate, no quote."""
    if not quoted:
        return None
    from core.pricing import convert  # noqa: PLC0415

    amount = convert(Money(Decimal(quoted[0]), quoted[1] or currency), currency)
    if amount is None:
        logger.warning('shipping: no %s to %s rate, so the quote is left out', quoted[1], currency)
    return amount


def _cheapest(rates: list, key: str) -> tuple[str, str] | None:
    priced = [r for r in rates or [] if r.get(key) not in (None, '')]
    if not priced:
        return None
    best = min(priced, key=lambda r: Decimal(str(r[key])))
    return str(best[key]), str(best.get('currency') or '').upper()


def _shippo_quote(rate, *, subtotal: Money, total_weight_kg: Decimal):
    """The cheapest live rate Shippo offers for the cart, or None."""
    from plugins.installed.shipping.labels import MIN_WEIGHT_KG, shippo_parcel  # noqa: PLC0415
    from plugins.installed.shipping.parcels import parcel_size_cm  # noqa: PLC0415

    cfg = _shipping_config()
    api_key = (cfg.get('shippo_api_key') or '').strip()
    places = _quote_places(rate, 'shippo', cfg) if api_key else None
    if places is None:
        return None
    payload = {
        'address_from': places[0],
        'address_to': places[1],
        'parcels': [
            shippo_parcel(
                max(total_weight_kg, MIN_WEIGHT_KG),
                parcel_size_cm(getattr(rate, '_lines', []), cfg),
            )
        ],
        'async': False,
    }

    def ask():
        import requests  # noqa: PLC0415

        resp = requests.post(
            'https://api.goshippo.com/shipments/',
            json=payload,
            headers={'Authorization': f'ShippoToken {api_key}'},
            timeout=8,
        )
        resp.raise_for_status()
        return _cheapest(resp.json().get('rates'), 'amount')

    return _in_cart_currency(_cached_quote('shippo', payload, ask), str(subtotal.currency))


def _easypost_quote(rate, *, subtotal: Money, total_weight_kg: Decimal):
    """The cheapest live rate EasyPost offers for the cart, or None. Past a customs
    border it quotes only with a declaration, so the goods' details go along."""
    from plugins.installed.shipping.labels import (  # noqa: PLC0415
        MIN_WEIGHT_KG,
        customs_for,
        easypost_parcel,
    )
    from plugins.installed.shipping.parcels import parcel_size_cm  # noqa: PLC0415

    cfg = _shipping_config()
    api_key = (cfg.get('easypost_api_key') or '').strip()
    places = _quote_places(rate, 'easypost', cfg) if api_key else None
    if places is None:
        return None
    lines = getattr(rate, '_lines', [])
    size = parcel_size_cm(lines, cfg) or _EASYPOST_BOX_CM
    shipment = {
        'from_address': places[0],
        'to_address': places[1],
        'parcel': easypost_parcel(max(total_weight_kg, MIN_WEIGHT_KG), size),
    }

    def ask():
        import requests  # noqa: PLC0415

        customs = customs_for('easypost', api_key, lines, cfg, *places)
        resp = requests.post(
            'https://api.easypost.com/v2/shipments',
            auth=(api_key, ''),
            json={'shipment': {**shipment, **customs}},
            timeout=8,
        )
        resp.raise_for_status()
        return _cheapest(resp.json().get('rates'), 'rate')

    return _in_cart_currency(_cached_quote('easypost', shipment, ask), str(subtotal.currency))


def _bookvault_quote(rate, *, subtotal: Money, total_weight_kg: Decimal):
    """Live rate from Bookvault's POD shipping API.

    Cart-aware (uses ISBN-13 line items + destination country/postcode)
    and binding-aware (if ``rate.metadata['bookvault_servid']`` is set,
    we return the matching BV service; otherwise the cheapest).

    Returns ``None`` when:
      * Bookvault isn't configured (no token/storeID)
      * the cart has no ISBN-13 lines (= not a book-fulfilment cart)
      * the destination country isn't on the rate's zone
      * BV's API is down / returns no services
    """
    cart = getattr(rate, '_cart', None)
    if cart is None:
        return None
    country = getattr(rate, '_country', '') or ''
    if not country:
        return None

    # BV's API accepts an empty postcode for international quotes.
    dest = getattr(rate, '_address', None) or {}
    postcode = dest.get('zip') or dest.get('postal_code') or ''

    try:
        from plugins.installed.bookvault.services import get_shipping_rates  # noqa: PLC0415
    except Exception as e:  # noqa: BLE001
        logger.warning('bookvault: import failed: %s', e)
        return None

    services = get_shipping_rates(
        cart=cart,
        country_code=country,
        postcode=postcode,
    )
    if not services:
        return None

    # If the merchant pinned a specific BV service ID on the rate row,
    # honour it; else return the cheapest BV service.
    metadata = getattr(rate, 'metadata', None) or {}
    target_servid = (metadata.get('bookvault_servid') or '').strip()
    if target_servid:
        services = [s for s in services if s['id'] == target_servid]
        if not services:
            return None

    cheapest = min(services, key=lambda s: s['amount'])
    return Money(Decimal(str(cheapest['amount'])), str(subtotal.currency))


def product_weight_kg(product, variant=None) -> Decimal:
    """One unit's weight in kg (0 when neither names one). A variant's own
    weight wins over its product's and is in the product's unit."""
    w = getattr(variant, 'weight', None)
    if w is None:
        w = getattr(product, 'weight', None)
    if w is None:
        return Decimal('0')
    unit = (getattr(product, 'weight_unit', 'kg') or 'kg').lower()
    try:
        w_d = Decimal(str(w))
    except Exception:  # noqa: BLE001
        return Decimal('0')
    if unit in ('kg', 'kgs'):
        return w_d
    if unit in ('g', 'gram', 'grams'):
        return w_d / Decimal('1000')
    if unit in ('lb', 'lbs', 'pound', 'pounds'):
        return w_d * Decimal('0.453592')
    return w_d


def has_live_rate(country: str, region: str = '') -> bool:
    """Whether a live carrier rate is on for this place, priced or not."""
    return any(
        zone.rates.filter(is_active=True, computation__startswith='carrier_').exists()
        for zone in _matching_zones(country, region)
    )


def has_rates() -> bool:
    """Whether the store charges for delivery anywhere."""
    from plugins.installed.shipping.models import ShippingRate  # noqa: PLC0415

    return ShippingRate.objects.filter(is_active=True).exists()


def list_available_rates(
    *, cart, country: str, region: str = '', address: dict | None = None, rate_id: str = ''
):
    """Return all shippable rates for the cart + address. ``address`` is the buyer's whole
    address, which a live carrier quote needs. ``rate_id`` prices that one alone, so a
    fixed rate waits for no carrier."""
    # Carriers are asked about the same code the zones are matched with.
    country = normalise_country(country)
    if country and address:
        address = {**address, 'country': country}
    items = list(cart.items.select_related('product', 'variant').all())
    if not items:
        return []
    subtotal_amount = sum(Decimal(i.unit_price.amount) * i.quantity for i in items)
    currency = str(items[0].unit_price.currency)
    subtotal = Money(subtotal_amount, currency)

    # A download in the same cart adds neither weight nor size to the parcel.
    from plugins.installed.orders.services import line_ships  # noqa: PLC0415

    lines = [(i, i.quantity) for i in items if line_ships(i)]
    total_weight_kg = sum(
        (product_weight_kg(i.product, i.variant) * qty for i, qty in lines), Decimal('0')
    )

    out = []
    seen_zones = set()
    for zone in _matching_zones(country, region):
        if zone.id in seen_zones:
            continue
        seen_zones.add(zone.id)
        for rate in zone.rates.filter(is_active=True).order_by('priority'):
            if rate_id and str(rate.id) != rate_id:
                continue
            # Carrier adapters (Shippo, EasyPost, Bookvault) read these
            # transient attributes off the rate instance. Setting them
            # here is the only place the cart + destination cross the
            # function boundary into _quote_one → _carrier_quote.
            rate._cart = cart
            rate._country = country
            rate._region = region
            rate._address = address
            rate._lines = lines
            amount = _quote_one(rate, subtotal=subtotal, total_weight_kg=total_weight_kg)
            if amount is None:
                continue
            out.append(
                {
                    'rate_id': str(rate.id),
                    'name': rate.name,
                    'amount': amount,
                    'estimated_days_min': rate.estimated_days_min,
                    'estimated_days_max': rate.estimated_days_max,
                    'zone': zone.name,
                }
            )
    return out


def quote_rate(*, cart, rate_id: str, country: str, region: str = '', address: dict | None = None):
    """Quote a specific rate by id."""
    rates = list_available_rates(
        cart=cart, country=country, region=region, address=address, rate_id=str(rate_id)
    )
    return rates[0] if rates else None
