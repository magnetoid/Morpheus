"""Linda's tools that change a customer's record or addresses.

Four things stay a person's: a staff account, the email someone signs in with, whether
that email is verified, and somebody's choice about marketing (the newsletter keeps it).
"""

from __future__ import annotations

from django.core.exceptions import ValidationError

from morpheus.core import ToolError, ToolResult, tool

_PROFILE = {
    'first_name': {'type': 'string'},
    'last_name': {'type': 'string'},
    'phone': {'type': 'string'},
    'company': {'type': 'string'},
}

_ADDRESS = {
    'address_type': {'type': 'string', 'enum': ['shipping', 'billing']},
    'first_name': {'type': 'string'},
    'last_name': {'type': 'string'},
    'company': {'type': 'string'},
    'address_line1': {'type': 'string'},
    'address_line2': {'type': 'string'},
    'city': {'type': 'string'},
    'state': {'type': 'string'},
    'postal_code': {'type': 'string'},
    'country': {'type': 'string', 'description': 'Two-letter code.'},
    'phone': {'type': 'string'},
    'is_default': {'type': 'boolean'},
}


def _customer(email: str):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.filter(email__iexact=(email or '').strip()).first()
    if user is None:
        raise ToolError(f'No customer has the email {email}.')
    if user.is_staff or user.is_superuser:
        raise ToolError('That is a staff account: change it on its own page.')
    return user


def _set(row, fields: dict, known: dict) -> list[str]:
    changed = [key for key in known if fields.get(key) is not None]
    for key in changed:
        value = fields[key]
        setattr(row, key, value.strip() if isinstance(value, str) else value)
    return changed


def _clean(row, fields: list[str]) -> None:
    """ToolError when one of ``fields`` does not fit its column."""
    skip = [f.name for f in row._meta.concrete_fields if f.name not in fields]
    try:
        row.clean_fields(exclude=skip)
    except ValidationError as e:
        said = '; '.join(f'{k}: {" ".join(v)}' for k, v in e.message_dict.items())
        raise ToolError(f'Not saved. {said}') from None


def _row(user) -> dict:
    return {
        'id': str(user.pk),
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'phone': user.phone,
        'company': user.company,
        'accepts_marketing': user.accepts_marketing,
    }


@tool(
    name='customers.create',
    description=(
        'Add a customer by email. They get no password, no email and no marketing: they sign '
        'in with a code when they want to.'
    ),
    scopes=['customers.write'],
    schema={
        'type': 'object',
        'properties': {'email': {'type': 'string'}, **_PROFILE},
        'required': ['email'],
    },
    requires_approval=True,
)
def customers_create_tool(*, email: str, **fields) -> ToolResult:
    from django.contrib.auth import get_user_model

    email = (email or '').strip().lower()
    User = get_user_model()
    if User.objects.filter(email__iexact=email).exists():
        raise ToolError(f'A customer with the email {email} already exists.')
    user = User(email=email, username=email[:150], source='agent')
    changed = _set(user, fields, _PROFILE)
    _clean(user, ['email', *changed])
    user.set_unusable_password()
    user.save()
    return ToolResult(output=_row(user), display=f'Added {user.email}')


@tool(
    name='customers.update',
    description=(
        "Change a customer's name, phone or company. Only the fields given change. Their email "
        'and their marketing choice cannot be changed here.'
    ),
    scopes=['customers.write'],
    schema={
        'type': 'object',
        'properties': {
            'email': {'type': 'string', 'description': 'Whose record to change.'},
            **_PROFILE,
        },
        'required': ['email'],
    },
    requires_approval=True,
)
def customers_update_tool(*, email: str, **fields) -> ToolResult:
    user = _customer(email)
    changed = _set(user, fields, _PROFILE)
    _clean(user, changed)
    if not changed:
        raise ToolError('Nothing to change was given.')
    user.save(update_fields=changed)
    return ToolResult(output=_row(user), display=f'Saved {user.email}')


def _address(user, address_id: str):
    for row in user.addresses.all():
        if str(row.pk) == str(address_id):
            return row
    raise ToolError(f'{user.email} has no address with the id {address_id}.')


@tool(
    name='customers.save_address',
    description=(
        'Add an address to a customer, or change one by the id customers.get gives. Orders '
        'already placed keep the address they were placed with.'
    ),
    scopes=['customers.write'],
    schema={
        'type': 'object',
        'properties': {
            'email': {'type': 'string', 'description': 'The customer.'},
            'address_id': {'type': 'string', 'description': 'Left out, a new address.'},
            **_ADDRESS,
        },
        'required': ['email'],
    },
    requires_approval=True,
)
def customers_save_address_tool(*, email: str, address_id: str = '', **fields) -> ToolResult:
    from plugins.installed.customers.models import Address

    user = _customer(email)
    if address_id:
        row = _address(user, address_id)
    else:
        if not fields.get('country'):
            raise ToolError('Give the country, as a two-letter code.')
        row = Address(customer=user, first_name=user.first_name, last_name=user.last_name)
    _set(row, fields, _ADDRESS)
    row.country = (row.country or '').upper()
    if len(row.country) != 2 or not row.country.isalpha():
        raise ToolError('The country is a two-letter code, like US or HR.')
    # Many countries have no state or county to give.
    _clean(row, [k for k in _ADDRESS if k != 'state' or row.state])
    row.save()
    return ToolResult(
        output={'id': str(row.pk), 'address': str(row), 'is_default': row.is_default},
        display=f'Saved the address of {user.email}',
    )


@tool(
    name='customers.delete_address',
    description="Remove one of a customer's saved addresses, by the id customers.get gives.",
    scopes=['customers.write'],
    schema={
        'type': 'object',
        'properties': {'email': {'type': 'string'}, 'address_id': {'type': 'string'}},
        'required': ['email', 'address_id'],
    },
    requires_approval=True,
)
def customers_delete_address_tool(*, email: str, address_id: str) -> ToolResult:
    user = _customer(email)
    _address(user, address_id).delete()
    return ToolResult(output={'deleted': address_id}, display=f'Removed an address of {user.email}')
