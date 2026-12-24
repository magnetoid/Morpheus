"""A shopper's addresses, written by one function for the account page and GraphQL."""

from __future__ import annotations

from plugins.installed.customers.models import Address

# Field → longest value the column takes.
LIMITS = {
    'first_name': 100,
    'last_name': 100,
    'company': 200,
    'address_line1': 255,
    'address_line2': 255,
    'city': 100,
    'state': 100,
    'postal_code': 20,
    'phone': 30,
}
REQUIRED = ('first_name', 'last_name', 'address_line1', 'city', 'postal_code', 'country')


def clean(data: dict) -> dict:
    """Typed-in values cut to their columns; the country as a two-letter upper-case code."""
    out = {key: str(data.get(key) or '').strip()[:limit] for key, limit in LIMITS.items()}
    out['country'] = str(data.get('country') or 'US').strip()[:2].upper()
    out['is_default'] = bool(data.get('is_default'))
    kind = data.get('address_type') or 'shipping'
    out['address_type'] = kind if kind in dict(Address.ADDRESS_TYPES) else 'shipping'
    return out


def problems(values: dict) -> list[str]:
    """The required fields left empty, and a country that is no two-letter code."""
    missing = [key for key in REQUIRED if not values.get(key)]
    if values.get('country') and not (len(values['country']) == 2 and values['country'].isalpha()):
        missing.append('country')
    return missing


def save(customer, data: dict, address: Address | None = None) -> Address:
    values = clean(data)
    if address is None:
        return Address.objects.create(customer=customer, **values)
    for key, value in values.items():
        setattr(address, key, value)
    address.save()
    return address


def remember(customer, data: dict) -> Address | None:
    """Keep the address a shopper just ordered to (checkout's "Save this info for
    next time"). The same street, postcode and country is kept once; a shopper's
    first address becomes their default. None when a required field is missing."""
    values = clean({**data, 'address_type': 'shipping'})
    if problems(values):
        return None
    # Among shipping addresses only: a billing address at the same place must not
    # stop this one being kept, since the checkout fills its form from shipping ones.
    same = Address.objects.filter(
        customer=customer,
        address_type='shipping',
        address_line1__iexact=values['address_line1'],
        postal_code__iexact=values['postal_code'],
        country=values['country'],
    ).first()
    if same is not None:
        return same
    values['is_default'] = not Address.objects.filter(customer=customer).exists()
    return Address.objects.create(customer=customer, **values)
