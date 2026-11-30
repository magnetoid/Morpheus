"""A canonical a person types must name a page the store serves (v0.203.0).

A page's canonical tells Google which address to index instead of this one. One
that names a page that is not there takes the page out of the index and, on
the product page, its structured data with it: a dotbooks product carried
``/p/<slug>/`` (a CMS route with no such page) and answered 404 at its
canonical while its own address worked.

``problem`` is asked wherever a person or a client writes one: the SEO panel
and GraphQL ``upsertSeoMeta``. The site audit checks the canonicals already
stored, since a page they name can go away later.

A canonical on another site is the merchant's call (a syndicated copy points
at the original) and is never fetched.
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

logger = logging.getLogger('morpheus.seo')

_USER_AGENT = 'MorpheusCanonicalCheck/1.0 (internal)'


def own_hosts() -> set[str]:
    """The store's host as ``site_base_url`` names it, with and without www."""
    from core.utils.site import site_base_url

    host = (urlsplit(site_base_url() or '').netloc or '').lower()
    if not host:
        return set()
    twin = host[4:] if host.startswith('www.') else f'www.{host}'
    return {host, twin}


def fetch(path: str, host: str) -> tuple[int, str]:
    """``(status, Location)`` of one of the store's own paths, rendered in
    process the way the site audit renders it: an internal request, so it is
    neither rate-limited nor logged as a visitor's 404."""
    from django.conf import settings
    from django.db import transaction
    from django.http.request import validate_host
    from django.test import Client
    from django.utils import translation

    from core.ratelimit import INTERNAL_REQUEST_ENVIRON_KEY

    # Asked under a host the store accepts, as the site audit asks: a twin it
    # does not list would answer 400 for every page.
    allowed = list(getattr(settings, 'ALLOWED_HOSTS', []) or [])
    if not validate_host(host, allowed):
        host = next((h for h in allowed if h and not h.startswith('.') and h != '*'), host)
    try:
        # The check runs inside the save that asked for it. Its own savepoint
        # keeps a failed query in the page it opens from aborting that save on
        # Postgres, and the page's language middleware leaves the caller's
        # language as it was.
        with translation.override(translation.get_language()), transaction.atomic():
            response = Client().get(
                path,
                HTTP_HOST=host,
                HTTP_USER_AGENT=_USER_AGENT,
                secure=True,
                **{INTERNAL_REQUEST_ENVIRON_KEY: True},
            )
            try:
                return response.status_code, response.get('Location', '') or ''
            finally:
                _close(response)
    except Exception:  # noqa: BLE001 — a page that raises is a page that does not work
        logger.warning('seo: opening %s for a canonical check raised', path, exc_info=True)
        return 0, ''


def _close(response) -> None:
    """Close a response the way the test client closes one.

    The client has already closed a plain response. It did so with Django's
    connection clean-up unhooked from ``request_finished``, because inside a
    transaction that clean-up closes the connection and rolls the save back.
    A second ``close()`` would fire it. Only a streamed response is still open,
    and it is closed the same guarded way.
    """
    if not getattr(response, 'streaming', False):
        return
    from django.core import signals
    from django.db import close_old_connections

    signals.request_finished.disconnect(close_old_connections)
    try:
        response.close()
    finally:
        signals.request_finished.connect(close_old_connections)


def problem(url: str) -> str:
    """Why ``url`` cannot be a page's canonical, or '' when it can.

    Blank is fine: the page then names its own address.
    """
    url = (url or '').strip()
    if not url:
        return ''
    try:
        parts = urlsplit(url)
    except ValueError:
        return 'That is not a web address. Write the full address, starting with https://.'
    if parts.scheme not in ('http', 'https') or not parts.netloc:
        return 'Write the full address, starting with https://.'
    host = parts.netloc.lower()
    if host not in own_hosts():
        return ''
    path = (parts.path or '/') + (f'?{parts.query}' if parts.query else '')
    return _answer_problem(path, *fetch(path, host))


def _answer_problem(path: str, status: int, location: str) -> str:
    """What is wrong with naming ``path`` as a canonical, given how it answered.

    Only an answer that says the page is not there, fails or moved refuses it;
    any other (a 403 a firewall adds, a 405) is not the store's to judge, and the
    value is kept.
    """
    if 300 <= status < 400:
        target = location or 'another address'
        return f'{path} redirects to {target}. Name the page it leads to instead.'
    if status in (404, 410):
        return f'No page answers at {path} (it returns {status}). Name a page that exists.'
    if status == 0 or status >= 500:
        return f'{path} could not be opened. Check that the page works, then save again.'
    return ''
