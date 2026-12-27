"""An exception, said in words a merchant can act on.

``explain(exc, 'Could not save the region')`` answers one sentence for the page and
puts the exception itself in the log. Until v0.248.0 some thirty dashboard screens
printed the exception: "duplicate key value violates unique constraint …",
"Can't switch from state 'shipped' using method 'confirm'".
"""

from __future__ import annotations

import logging
import smtplib
import socket
import ssl

import requests
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import DataError, IntegrityError

logger = logging.getLogger('morpheus.plain_errors')

#: An exception class of ours carries a sentence written for the person reading it.
_OURS = ('plugins.', 'core.', 'api.', 'themes.')
_NO_ANSWER = (
    "the other service didn't answer. Try again in a few minutes; if it goes on, the "
    'service may be down'
)
_UNKNOWN = 'something unexpected went wrong. The details are in the error log'


#: Failures whose class alone says what happened, the first that fits.
_BY_CLASS = (
    (DataError, 'one of the values is too long or not valid'),
    (
        smtplib.SMTPAuthenticationError,
        'the mail server refused the sign-in. Check the user name and password',
    ),
    (
        smtplib.SMTPRecipientsRefused,
        "the mail server refused the recipient's address. Check it for a typo",
    ),
    (smtplib.SMTPSenderRefused, "the mail server refused the sender's address"),
    (smtplib.SMTPDataError, 'the mail server refused the message'),
    (smtplib.SMTPNotSupportedError, "the mail server can't do that. Check its port and security"),
    (socket.gaierror, "the server's address could not be found. Check it for a typo"),
    (ssl.SSLError, 'no secure connection could be made. Check the port and its security'),
)


def _known(exc: BaseException, say: tuple) -> str:
    """The reason in plain words, or '' when nobody here knows it."""
    text = ''
    if isinstance(exc, ObjectDoesNotExist):
        text = 'it is no longer there. Reload the page'
    elif isinstance(exc, ValidationError):
        text = ' '.join(str(m) for m in exc.messages)
    elif (say and isinstance(exc, say)) or type(exc).__module__.startswith(_OURS):
        text = str(getattr(exc, 'message', '') or exc)
    elif isinstance(exc, IntegrityError):
        text = 'something it is linked to is missing or still uses it'
        if 'unique' in str(exc).lower():
            text = 'there is already one with the same details'
    elif type(exc).__name__ == 'TransitionNotAllowed':
        text = "its status doesn't allow that now. Reload the page to see where it stands"
    elif isinstance(exc, requests.HTTPError):
        text = _http_answer(exc)
    elif _is_connection_problem(exc):
        text = _NO_ANSWER
    else:
        text = next((words for cls, words in _BY_CLASS if isinstance(exc, cls)), '')
    return text


def _http_answer(exc: requests.HTTPError) -> str:
    status = getattr(exc.response, 'status_code', 0) or 0
    if status in (401, 403):
        return 'the other service refused the key or password. Check it'
    if status == 404:
        return 'the other service has nothing at that address. Check it for a typo'
    if status == 429:
        return 'the other service asks to wait. Try again in a few minutes'
    return _NO_ANSWER if status >= 500 else f'the other service refused the request ({status})'


def _is_connection_problem(exc: BaseException) -> bool:
    if isinstance(
        exc,
        (
            ConnectionError,
            TimeoutError,
            requests.ConnectionError,
            requests.Timeout,
            smtplib.SMTPServerDisconnected,
            smtplib.SMTPConnectError,
        ),
    ):
        return True
    # The queue and the cache: Redis is not there.
    return (
        type(exc).__module__.split('.')[0] in ('redis', 'kombu') and 'Error' in type(exc).__name__
    )


def reason(exc: BaseException, *, say: tuple = ()) -> str:
    """Why, without a full stop. ``say`` names built-in classes whose text the caller
    knows to be its own sentence (a service that raises ``ValueError('Choose a country.')``)."""
    from core.errors.services import redact_secrets

    known = redact_secrets(_known(exc, say)).strip()
    if known:
        logger.warning('shown to staff in plain words: %s', known, exc_info=exc)
    else:
        logger.error('%s: %s', type(exc).__name__, exc, exc_info=exc)
    return (known or _UNKNOWN)[:300].rstrip('. ')


def explain(exc: BaseException, what: str, *, say: tuple = ()) -> str:
    """One sentence or two for the page: ``what`` failed, and why."""
    return f'{what.rstrip(".: ")}: {reason(exc, say=say)}.'
