"""A headless shop signs a shopper in and keeps their addresses (R12, v0.234.0).

The code is the storefront's own rule (``core/auth/services.py``). A right code fires
``AUTH_SECOND_FACTOR`` before anyone is signed in (any answer refuses: a challenge page is
no GraphQL answer) and sends ``user_logged_in`` as ``login()`` would, so the sign-in log,
``last_login`` and the guest cart's move to the customer happen as on the storefront.
"""

from __future__ import annotations

import logging

import strawberry
from django.contrib.auth.signals import user_logged_in

from api.graphql_permissions import current_customer, get_request
from core import bot_check
from core.auth import customer_tokens
from core.auth.services import LOCKED, request_code, verify_code
from core.graphql.types import ErrorType
from core.hooks import MorpheusEvents, hook_registry
from plugins.installed.customers import addresses
from plugins.installed.customers.graphql.queries import (
    CustomerAddressType,
    CustomerType,
    address_type,
    customer_type,
)

logger = logging.getLogger('morpheus.customers.graphql')

_SIGN_IN_REQUIRED = ErrorType(code='SIGN_IN_REQUIRED', message='Sign in first.')
_ADDRESS_NOT_FOUND = ErrorType(code='NOT_FOUND', message='Address not found.')


@strawberry.type
class RequestCodePayload:
    ok: bool
    errors: list[ErrorType]


@strawberry.type
class VerifyCodePayload:
    customer_token: str | None
    customer: CustomerType | None
    errors: list[ErrorType]


@strawberry.type
class OkPayload:
    ok: bool
    errors: list[ErrorType]


@strawberry.type
class AddressPayload:
    address: CustomerAddressType | None
    errors: list[ErrorType]


@strawberry.input
class CustomerAddressInput:
    first_name: str
    last_name: str
    address_line1: str
    city: str
    postal_code: str
    country: str
    address_line2: str = ''
    company: str = ''
    state: str = ''
    phone: str = ''
    address_type: str = 'shipping'
    is_default: bool = False


def _refused(code: str, message: str) -> VerifyCodePayload:
    return VerifyCodePayload(
        customer_token=None, customer=None, errors=[ErrorType(code=code, message=message)]
    )


def _own_address(user, address_id):
    from django.core.exceptions import ValidationError

    from plugins.installed.customers.models import Address

    try:
        return Address.objects.get(pk=address_id, customer=user)
    except (Address.DoesNotExist, ValidationError, ValueError, TypeError):
        return None


@strawberry.type
class CustomersMutationExtension:
    @strawberry.mutation(
        description='Email a sign-in code. The answer is the same for every address.'
    )
    def customer_request_code(
        self, info: strawberry.Info, email: str, bot_token: str | None = None
    ) -> RequestCodePayload:
        request = get_request(info)
        if not bot_check.passes(request, 'sign_in', token=bot_token):
            return RequestCodePayload(
                ok=False, errors=[ErrorType(code='BOT_CHECK', message=bot_check.REFUSED)]
            )
        if not request_code(request, email):
            return RequestCodePayload(
                ok=False,
                errors=[ErrorType(code='INVALID', message='Enter a valid email address.')],
            )
        return RequestCodePayload(ok=True, errors=[])

    @strawberry.mutation(
        description='Sign in with the emailed code. Send the customerToken back as the '
        "X-Customer-Token header; an X-Cart-Token cart becomes the shopper's."
    )
    def customer_verify_code(
        self, info: strawberry.Info, email: str, code: str
    ) -> VerifyCodePayload:
        request = get_request(info)
        user, refused = verify_code(request, email, code)
        if refused == LOCKED:
            return _refused('LOCKED', 'Too many attempts. Try again in 15 minutes.')
        if user is None:
            return _refused('WRONG_CODE', "That code didn't work. Request a new one.")
        if user.is_staff or user.is_superuser or not user.is_active:
            return _refused('NOT_FOR_STAFF', 'Staff sign in on the dashboard.')
        try:
            second_factor = hook_registry.filter(
                MorpheusEvents.AUTH_SECOND_FACTOR,
                value=None,
                request=request,
                user=user,
                next='/',
                raise_errors=True,
            )
        except Exception:
            logger.exception('customerVerifyCode: second factor failed; refusing sign-in')
            second_factor = True
        if second_factor is not None:
            return _refused('SECOND_FACTOR_REQUIRED', 'Sign in on the store to finish.')
        token = customer_tokens.issue(user)
        user_logged_in.send(sender=user.__class__, request=request, user=user)
        return VerifyCodePayload(customer_token=token, customer=customer_type(user), errors=[])

    @strawberry.mutation(description="End every one of the signed-in shopper's tokens")
    def customer_sign_out(self, info: strawberry.Info) -> OkPayload:
        user = current_customer(info)
        request = get_request(info)
        if user is None or not getattr(request, '_morpheus_customer_token', False):
            return OkPayload(ok=False, errors=[_SIGN_IN_REQUIRED])
        customer_tokens.revoke(user)
        return OkPayload(ok=True, errors=[])

    @strawberry.mutation(description='Add an address, or change one when `id` is given')
    def save_address(
        self,
        info: strawberry.Info,
        input: CustomerAddressInput,
        id: strawberry.ID | None = None,
    ) -> AddressPayload:
        user = current_customer(info)
        if user is None:
            return AddressPayload(address=None, errors=[_SIGN_IN_REQUIRED])
        existing = None
        if id is not None:
            existing = _own_address(user, id)
            if existing is None:
                return AddressPayload(address=None, errors=[_ADDRESS_NOT_FOUND])
        data = {name: getattr(input, name) for name in CustomerAddressInput.__annotations__}
        missing = addresses.problems(addresses.clean(data))
        if missing:
            return AddressPayload(
                address=None,
                errors=[ErrorType(code='INVALID', message='Fill in: ' + ', '.join(missing))],
            )
        return AddressPayload(address=address_type(addresses.save(user, data, existing)), errors=[])

    @strawberry.mutation(description="Delete one of the signed-in shopper's addresses")
    def delete_address(self, info: strawberry.Info, id: strawberry.ID) -> OkPayload:
        user = current_customer(info)
        if user is None:
            return OkPayload(ok=False, errors=[_SIGN_IN_REQUIRED])
        address = _own_address(user, id)
        if address is None:
            return OkPayload(ok=False, errors=[_ADDRESS_NOT_FOUND])
        address.delete()
        return OkPayload(ok=True, errors=[])
