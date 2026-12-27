"""One parse per query text.

Before Strawberry runs a request, the cache middleware, the limits check and the
cache tagger each parsed its text again. A store's clients send a handful of
distinct queries, so the parsed document is kept by its text; a document is
never changed by its readers, and each check still walks it on every request.

Only short texts are kept: the kept set is bounded by count, and a caller who
sent many long, distinct queries would otherwise decide how much memory it holds.
"""

from __future__ import annotations

import functools

#: Longer query texts are parsed each time and never kept.
KEPT_UP_TO = 2000


def _parse(query: str):
    import graphql  # noqa: PLC0415

    try:
        # No locations: no reader uses them, and they pin every token of the text.
        return graphql.parse(query, no_location=True)
    except Exception:  # noqa: BLE001 — Strawberry reports the canonical error
        return None


_kept = functools.lru_cache(maxsize=128)(_parse)


def parsed_document(query: str):
    """The parsed GraphQL document for ``query``, or None when it does not parse."""
    return _kept(query) if len(query) <= KEPT_UP_TO else _parse(query)
