"""Download DB-IP's free country database (IP to Country Lite, CC BY 4.0).

Used three ways: the Docker build (``python -m core.geo_fetch <dest>``, no Django
needed), ``manage.py update_geoip`` and the monthly task
``core.tasks.update_geoip_database``. DB-IP publishes a file per month; early in
a month it may not be out yet, so last month's is tried next. The file in place is
replaced only by one that opens and answers a lookup, and only all at once
(``os.replace``), so a failed or partial download leaves the old one working.
"""

from __future__ import annotations

import gzip
import logging
import os
import sys
import tempfile
import urllib.request
from datetime import date
from pathlib import Path

logger = logging.getLogger(__name__)

_URL = 'https://download.db-ip.com/free/dbip-country-lite-{y:04d}-{m:02d}.mmdb.gz'
#: The country file is about 8 MB; anything far bigger is not it.
_MAX_BYTES = 64 * 1024 * 1024


def url_for(month: date) -> str:
    return _URL.format(y=month.year, m=month.month)


def _months(today: date):
    yield today.replace(day=1)
    first = today.replace(day=1)
    yield (
        first.replace(year=first.year - 1, month=12)
        if first.month == 1
        else first.replace(month=first.month - 1)
    )


def valid_database(path: str | os.PathLike) -> bool:
    """Whether the file is a country database that answers a lookup."""
    try:
        import maxminddb

        with maxminddb.open_database(str(path)) as reader:
            if 'country' not in str(reader.metadata().database_type).lower():
                return False
            record = reader.get('1.1.1.1') or reader.get('8.8.8.8') or {}
            return bool((record.get('country') or {}).get('iso_code'))
    except Exception:  # noqa: BLE001
        return False


def _download(url: str, opener) -> bytes:
    with opener(url, timeout=60) as resp:
        data = resp.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError('download too large')
    return gzip.decompress(data)


def _urlopen(url: str, timeout=None):
    """urlopen with certifi's certificates where installed (requests ships it):
    some Python builds have no system bundle and refuse every https address."""
    import ssl

    try:
        import certifi

        context = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        context = ssl.create_default_context()
    # DB-IP answers 403 to urllib's own "Python-urllib/3.x" agent.
    request = urllib.request.Request(url, headers={'User-Agent': 'Morpheus-geo-fetch/1.0'})  # noqa: S310  # nosec B310
    return urllib.request.urlopen(request, timeout=timeout, context=context)  # noqa: S310  # nosec B310 — a fixed https address


def fetch(dest, *, today: date | None = None, opener=None, validate=valid_database) -> bool:
    """Put this month's (else last month's) database at ``dest``. True when replaced."""
    dest = Path(dest)
    opener = opener or _urlopen
    today = today or date.today()
    for month in _months(today):
        try:
            data = _download(url_for(month), opener)
        except Exception as exc:  # noqa: BLE001 — not published yet, or the network failed
            logger.info('geo: %s not fetched (%s)', url_for(month), exc)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix='.country-', suffix='.mmdb')
        try:
            with os.fdopen(fd, 'wb') as fh:
                fh.write(data)
            if not validate(tmp):
                continue
            os.chmod(tmp, 0o644)
            os.replace(tmp, dest)
            return True
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    return False


if __name__ == '__main__':  # the Docker build: never fail the build over this file
    target = sys.argv[1] if len(sys.argv) > 1 else 'geo/country.mmdb'
    print('country database:', 'fetched' if fetch(target) else 'not fetched')
