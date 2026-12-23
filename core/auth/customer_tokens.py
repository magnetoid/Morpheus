"""Customer tokens: a shopper signed in to GraphQL without a cookie (R12, v0.234.0).

A token is signed (its own salt) and names the customer and the token version kept in
``metadata['token_version']``; signing out bumps the version, which ends every token. It
lasts ``MAX_AGE``. A staff member, superuser or inactive account never gets one and an old
one stops working for them: a token user would pass every ``is_staff`` check in the API.
"""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ValidationError

SALT = 'morpheus.customer-token'
MAX_AGE = timedelta(days=30)
HEADER = 'HTTP_X_CUSTOMER_TOKEN'


class NotForStaff(Exception):
    """Staff sign in on the dashboard, never with a customer token."""


def _usable(user) -> bool:
    return bool(user and user.is_active and not user.is_staff and not user.is_superuser)


def _version(user) -> int:
    try:
        return int((getattr(user, 'metadata', None) or {}).get('token_version') or 0)
    except (TypeError, ValueError):
        return 0


def issue(user) -> str:
    if not _usable(user):
        raise NotForStaff
    return signing.TimestampSigner(salt=SALT).sign(f'{user.pk}:{_version(user)}')


def user_for(token):
    """The customer a token names, or None (edited, expired, revoked, staff, inactive)."""
    if not token or not isinstance(token, str) or len(token) > 300:
        return None
    try:
        value = signing.TimestampSigner(salt=SALT).unsign(token, max_age=MAX_AGE)
        pk, version = value.rsplit(':', 1)
        user = get_user_model().objects.get(pk=pk)
    except (signing.BadSignature, ValueError, ValidationError, get_user_model().DoesNotExist):
        return None
    if not _usable(user) or str(_version(user)) != version:
        return None
    return user


def revoke(user) -> None:
    """End every token of `user`."""
    metadata = dict(getattr(user, 'metadata', None) or {})
    metadata['token_version'] = _version(user) + 1
    user.metadata = metadata
    user.save(update_fields=['metadata'])
