"""The signed-in shopper over GraphQL: who they are and their addresses (R12, v0.234.0)."""

from __future__ import annotations

import strawberry

from api.graphql_permissions import current_customer


@strawberry.type
class CustomerType:
    id: strawberry.ID
    email: str
    first_name: str
    last_name: str


@strawberry.type
class CustomerAddressType:
    id: strawberry.ID
    address_type: str
    first_name: str
    last_name: str
    company: str
    address_line1: str
    address_line2: str
    city: str
    state: str
    postal_code: str
    country: str
    phone: str
    is_default: bool


def customer_type(user) -> CustomerType:
    return CustomerType(
        id=strawberry.ID(str(user.pk)),
        email=user.email or '',
        first_name=user.first_name or '',
        last_name=user.last_name or '',
    )


def address_type(address) -> CustomerAddressType:
    return CustomerAddressType(
        id=strawberry.ID(str(address.pk)),
        **{
            name: getattr(address, name)
            for name in CustomerAddressType.__annotations__
            if name != 'id'
        },
    )


@strawberry.type
class CustomersQueryExtension:
    @strawberry.field(description='The signed-in shopper, or null')
    def me(self, info: strawberry.Info) -> CustomerType | None:
        user = current_customer(info)
        return customer_type(user) if user is not None else None

    @strawberry.field(description="The signed-in shopper's addresses, default first")
    def my_addresses(self, info: strawberry.Info) -> list[CustomerAddressType]:
        user = current_customer(info)
        if user is None:
            return []
        return [address_type(a) for a in user.addresses.order_by('-is_default', '-created_at')]
