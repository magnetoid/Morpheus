"""A product's size, country of origin and HS code, read the same way by every door.

The product form, the catalog service (Linda, GraphQL, MCP) and the CSV import all
call ``clean``. The shipping app reads the stored values: parcel sizes for carriers
and the goods' lines on a customs declaration.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

SIDES = ('length', 'width', 'height')
UNITS = ('cm', 'in')
FIELDS = (*SIDES, 'size_unit', 'origin_country', 'hs_code')
_MAX_SIDE = Decimal('99999.99')


class ShippingDetailError(ValueError):
    """Why a value cannot be stored, in words for the merchant."""


def _side(field: str, text: str) -> Decimal | None:
    if not text:
        return None
    try:
        value = Decimal(text.replace(',', '.'))
    except InvalidOperation:
        value = Decimal('NaN')
    if not value.is_finite():
        raise ShippingDetailError(f'{field.capitalize()} must be a number.')
    if not 0 < value <= _MAX_SIDE:
        raise ShippingDetailError(f'{field.capitalize()} must be more than 0.')
    return value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP) or Decimal('0.01')


def clean(field: str, raw):
    """``raw`` as ``field`` is stored; blank clears it. Raises ``ShippingDetailError``."""
    text = '' if raw is None else str(raw).strip()
    if field in SIDES:
        return _side(field, text)
    if field == 'size_unit':
        unit = text.lower() or 'cm'
        if unit not in UNITS:
            raise ShippingDetailError('The size unit is cm or in.')
        return unit
    if field == 'origin_country':
        from core.utils.countries import country_choices, normalise_country

        code = normalise_country(text)
        if text and code not in dict(country_choices('en')):
            raise ShippingDetailError(f'Country of origin: {text[:40]} is not a country code.')
        return code
    digits = ''.join(text.replace('.', ' ').replace('-', ' ').split())
    if digits and not (digits.isascii() and digits.isdigit() and 6 <= len(digits) <= 12):
        raise ShippingDetailError('An HS code is 6 to 12 digits, such as 4901.99.')
    return digits
