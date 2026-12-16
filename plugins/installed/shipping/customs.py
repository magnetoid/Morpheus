"""Customs: which parcels cross a border, and what is declared about their goods.

The goods' lines come from each product's country of origin and HS code (catalog),
with the store's defaults standing in. ``labels.py`` and ``services.py`` hand the
declaration to the carrier; the order page's panel and Linda show the same lines to a
merchant who fills the form in by hand. No duty is worked out here.
"""

from __future__ import annotations

from decimal import Decimal

from core.utils.countries import normalise_country, store_country

#: Countries that form one customs area.
_AREAS = (
    frozenset(
        {
            *('AT', 'BE', 'BG', 'HR', 'CY', 'CZ', 'DK', 'EE', 'FI', 'FR', 'DE', 'GR', 'HU'),
            *('IE', 'IT', 'LV', 'LT', 'LU', 'MT', 'NL', 'PL', 'PT', 'RO', 'SK', 'SI', 'ES'),
            *('SE', 'MC'),
        }
    ),
    frozenset({'CH', 'LI'}),
    frozenset({'GB', 'IM'}),
    frozenset({'US', 'PR'}),
)
#: Postcodes of places outside their country's customs or VAT area: the Canary Islands,
#: Ceuta and Melilla; Büsingen and Heligoland; Livigno. A parcel there needs the form.
#: The same for France's overseas departments and territories written as France, and for
#: US military mail, Guam and the US Virgin Islands.
_APART = {
    'ES': ('35', '38', '51', '52'),
    'DE': ('78266', '27498'),
    'IT': ('23041',),
    'FR': ('97', '984', '986', '987', '988'),
    'US': ('008', '09', '340', '962', '963', '964', '965', '966', '969'),
}
#: A US export below this value needs no filing, only the exemption's name.
_US_EXEMPT_BELOW = Decimal('2500')
_OZ_PER_KG = Decimal('35.274')


def _place(address: dict) -> tuple[str, str]:
    """An address's country, and its postcode when that place stands apart."""
    address = address or {}
    country = normalise_country(address.get('country'))
    postcode = str(address.get('zip') or address.get('postal_code') or '').replace(' ', '')
    apart = country and postcode.startswith(_APART.get(country, ()))
    return country, postcode[:2] if apart else ''


def crosses_border(origin: dict, destination: dict) -> bool:
    """Whether goods between the two addresses pass customs; False when a country is
    not known."""
    (from_country, from_apart), (to_country, to_apart) = _place(origin), _place(destination)
    if not from_country or not to_country:
        return False
    if from_apart or to_apart:
        return (from_country, from_apart) != (to_country, to_apart)
    if from_country == to_country:
        return False
    return not any(from_country in area and to_country in area for area in _AREAS)


def store_origin(cfg: dict | None = None) -> dict:
    """Where parcels leave from: a carrier's origin address, else the store's country. That
    country's own default is no answer: a store that never set it would see a customs
    border on every order."""
    from plugins.installed.shipping.services import _shipping_config  # noqa: PLC0415

    cfg = _shipping_config() if cfg is None else cfg
    for key in ('shippo_default_address', 'easypost_default_address'):
        address = cfg.get(key)
        if isinstance(address, dict) and normalise_country(address.get('country')):
            return address
    from core.models import StoreSettings  # noqa: PLC0415

    country = store_country()
    unset = StoreSettings._meta.get_field('country').default
    return {'country': '' if country == unset else country}


def _default(cfg: dict, field: str, key: str) -> str:
    from plugins.installed.catalog.shipping_details import (  # noqa: PLC0415
        ShippingDetailError,
        clean,
    )

    try:
        return clean(field, cfg.get(key))
    except ShippingDetailError:
        return ''


def declared_lines(lines, cfg: dict | None = None) -> list[dict]:
    """What is declared about ``[(line, units)]``: totals per line, as carriers ask.

    The value is the price on the line; a line that cost nothing (a gift) declares
    the product's price, because goods of no value are refused."""
    from plugins.installed.shipping.services import (  # noqa: PLC0415
        _shipping_config,
        product_weight_kg,
    )

    cfg = _shipping_config() if cfg is None else cfg
    origin = _default(cfg, 'origin_country', 'customs_default_origin')
    code = _default(cfg, 'hs_code', 'customs_default_hs_code')
    out = []
    for item, qty in lines:
        product = item.product
        price = item.unit_price
        if not price.amount and product is not None and product.price:
            price = product.price
        out.append(
            {
                'product': product,
                'description': getattr(item, 'product_name', '') or getattr(product, 'name', ''),
                'quantity': qty,
                'weight_kg': product_weight_kg(product, item.variant) * qty,
                'value': Decimal(price.amount) * qty,
                'currency': str(price.currency),
                'origin': getattr(product, 'origin_country', '') or origin,
                'hs_code': getattr(product, 'hs_code', '') or code,
            }
        )
    return out


def missing(declared: list[dict], cfg: dict) -> str:
    """What keeps a declaration from being made, as a sentence; '' when nothing does."""
    if not str(cfg.get('customs_signer') or '').strip():
        return (
            'This parcel crosses a customs border: enter who signs customs declarations on '
            'the Shipping page first.'
        )
    nameless = [line['description'] for line in declared if not line['origin']]
    if nameless:
        more = f' and {len(nameless) - 3} more' if len(nameless) > 3 else ''
        return (
            'This parcel crosses a customs border: add the country of origin of '
            f'{", ".join(nameless[:3])}{more}, or a default one on the Shipping page.'
        )
    return ''


def _weights(declared: list[dict], least_kg: Decimal) -> list[Decimal]:
    """Each line's weight, adding up to no more than the parcel's ``least_kg``. Customs take
    no line of 0, so one that names none gets 10 g, or an even share when none does."""
    known = any(line['weight_kg'] for line in declared)
    unknown = Decimal('0.01') if known else least_kg / len(declared)
    weights = [line['weight_kg'] or unknown for line in declared]
    over = sum(weights) / least_kg
    return [weight / over for weight in weights] if over > 1 else weights


def _us_exempt(declared: list[dict], origin: dict) -> bool:
    """Whether a US export is small enough to need no filing (unknown value: no claim)."""
    from djmoney.money import Money  # noqa: PLC0415

    from core.pricing import convert  # noqa: PLC0415

    if normalise_country(origin.get('country')) != 'US':
        return False
    values = [convert(Money(line['value'], line['currency']), 'USD') for line in declared]
    return None not in values and sum(v.amount for v in values) < _US_EXEMPT_BELOW


def declaration(provider: str, lines, cfg: dict, origin: dict, least_kg: Decimal) -> dict:
    """The declaration of ``lines`` in ``provider``'s shape. Check ``missing`` first."""
    declared = declared_lines(lines, cfg)
    weights = _weights(declared, least_kg)
    signer = str(cfg.get('customs_signer') or '').strip()
    exempt = _us_exempt(declared, origin)
    if provider == 'shippo':
        items = []
        for line, weight in zip(declared, weights, strict=True):
            item = {
                'description': line['description'][:200],
                'quantity': line['quantity'],
                'net_weight': str(max(int(weight * 1000), 1)),
                'mass_unit': 'g',
                'value_amount': f'{line["value"]:.2f}',
                'value_currency': line['currency'],
                'origin_country': line['origin'],
            }
            if line['hs_code']:
                item['tariff_number'] = line['hs_code']
            items.append(item)
        out = {
            'contents_type': 'MERCHANDISE',
            'non_delivery_option': 'RETURN',
            'certify': True,
            'certify_signer': signer,
            'items': items,
        }
        if exempt:
            out['eel_pfc'] = 'NOEEI_30_37_a'
        return out
    items = []
    for line, weight in zip(declared, weights, strict=True):
        item = {
            'description': line['description'][:200],
            'quantity': line['quantity'],
            'weight': round(float(weight * _OZ_PER_KG), 3),
            'value': float(round(line['value'], 2)),
            'currency': line['currency'],
            'origin_country': line['origin'],
        }
        if line['hs_code']:
            item['hs_tariff_number'] = line['hs_code']
        items.append(item)
    out = {
        'contents_type': 'merchandise',
        'restriction_type': 'none',
        'non_delivery_option': 'return',
        'customs_certify': True,
        'customs_signer': signer,
        'customs_items': items,
    }
    if exempt:
        out['eel_pfc'] = 'NOEEI 30.37(a)'
    return out


def order_customs(order) -> dict | None:
    """The goods of ``order`` that ship, for the order page and Linda; None for an order
    that ships nothing or crosses no customs border."""
    from plugins.installed.orders.services import line_ships  # noqa: PLC0415
    from plugins.installed.shipping.services import _shipping_config  # noqa: PLC0415

    cfg = _shipping_config()
    if not crosses_border(store_origin(cfg), order.shipping_address or {}):
        return None
    lines = [
        (item, item.quantity)
        for item in order.items.select_related('product', 'variant')
        if line_ships(item)
    ]
    if not lines:
        return None
    declared = declared_lines(lines, cfg)
    return {'lines': declared, 'missing': missing(declared, cfg)}


def import_charges_text(address: dict | None) -> str:
    """The checkout's notice that import charges may be due, while the store shows it
    and ``address`` is past a customs border."""
    from plugins.installed.shipping.services import _shipping_config  # noqa: PLC0415

    cfg = _shipping_config()
    if not cfg.get('import_charges_notice') or not isinstance(address, dict):
        return ''
    if not crosses_border(store_origin(cfg), address):
        return ''
    from django.utils.translation import gettext  # noqa: PLC0415

    return str(cfg.get('import_charges_text') or '').strip() or gettext(
        'This order ships from another customs area. Import duty, tax or a handling fee '
        'may be due when it arrives.'
    )
