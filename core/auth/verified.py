"""Whether a person has shown that their email address is theirs.

Signing up proves nothing about it (``ACCOUNT_EMAIL_VERIFICATION`` is 'optional').
An emailed sign-in code or a confirmed link does, and allauth's ``EmailAddress`` keeps
it, per address: a person who changes their email starts unconfirmed again. Whatever
trusts someone *because of* their address (a company's credit) asks here.
"""

from __future__ import annotations

import logging

from django.db import DatabaseError, transaction

logger = logging.getLogger('morpheus.auth')


def record(user, email: str) -> None:
    """Keep that ``user`` controls ``email``. Never raises: a sign-in must not fail on it."""
    from allauth.account.models import EmailAddress

    email = (email or '').strip().lower()
    if not email or getattr(user, 'pk', None) is None:
        return
    try:
        with transaction.atomic():
            found = EmailAddress.objects.filter(user=user, email__iexact=email).first()
            if found is None:
                EmailAddress.objects.create(user=user, email=email, verified=True)
            elif not found.verified:
                found.verified = True
                found.save(update_fields=['verified'])
    except DatabaseError:  # another account confirmed the same address first
        logger.warning('auth: a confirmed email could not be recorded', exc_info=True)


def is_verified(user) -> bool:
    """Whether ``user``'s present email address is one they confirmed."""
    from allauth.account.models import EmailAddress

    email = (getattr(user, 'email', '') or '').strip()
    if not email or getattr(user, 'pk', None) is None:
        return False
    return EmailAddress.objects.filter(user=user, email__iexact=email, verified=True).exists()
