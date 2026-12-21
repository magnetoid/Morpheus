"""Which country a visit comes from: one answer for every reader.

Cloudflare's ``CF-IPCountry`` label wins where a store is behind Cloudflare.
Elsewhere (Dawnchild's own server, a self-hosted store, a store whose address is
DNS only) the visitor's address is looked up in a country database on the store's
own server: DB-IP's free "IP to Country Lite" file (CC BY 4.0), fetched when the
image is built and refreshed monthly (``core/geo_fetch.py``). The address is only
read in memory; no reader keeps it, and nothing is sent anywhere.

Readers: analytics (a visit's country), the sale-country rule
(``core.sale_countries.connection_country``) and markets. A store without the file
knows no country, as before.
"""

from __future__ import annotations

import ipaddress
import logging
import os
import threading

from django.conf import settings

logger = logging.getLogger(__name__)

#: Cloudflare's labels for "no country": unknown and Tor.
_NO_COUNTRY = frozenset({'XX', 'T1'})

_lock = threading.Lock()
_state: dict = {'key': None, 'reader': None}


def _path() -> str:
    return str(getattr(settings, 'GEOIP_COUNTRY_DB', '') or '')


def _reader():
    """The open database, reopened when the file is replaced; None without one."""
    path = _path()
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (path, st.st_mtime_ns, st.st_size)
    if _state['key'] == key:
        return _state['reader']
    with _lock:
        if _state['key'] != key:
            reader = None
            try:
                import maxminddb

                reader = maxminddb.open_database(path)
            except Exception:  # noqa: BLE001 — a broken file means no country, never an error page
                logger.warning('geo: the country database at %s could not be read', path)
            # The old reader is left to the garbage collector, not closed: a
            # request on another thread may still be reading it.
            _state.update(key=key, reader=reader)
    return _state['reader']


def forget() -> None:
    """Drop the open database (tests change the path)."""
    with _lock:
        _state.update(key=None, reader=None)


def in_use() -> bool:
    """Whether this store has a country database it can read."""
    return _reader() is not None


def country_of_ip(ip: str | None) -> str:
    """The two-letter country of a public address, '' when it is not known."""
    try:
        addr = ipaddress.ip_address(str(ip or '').strip())
    except ValueError:
        return ''
    if not addr.is_global:
        return ''
    reader = _reader()
    if reader is None:
        return ''
    try:
        record = reader.get(str(addr)) or {}
    except Exception:  # noqa: BLE001
        return ''
    code = str((record.get('country') or {}).get('iso_code') or '').upper()
    return code if len(code) == 2 and code.isalpha() else ''


def cloudflare_country(request) -> str:
    """Cloudflare's label for the visit, '' when it gave none."""
    meta = getattr(request, 'META', None) or {}
    code = str(meta.get('HTTP_CF_IPCOUNTRY', '') or '').strip().upper()
    if len(code) != 2 or not code.isalpha() or code in _NO_COUNTRY:
        return ''
    return code


def country(request) -> str:
    """The visit's two-letter country: Cloudflare's label, else the local lookup."""
    if request is None:
        return ''
    code = cloudflare_country(request)
    if code:
        return code
    from core.ratelimit import client_ip_address

    return country_of_ip(client_ip_address(request))
