"""The limiter for /graphql and /api: a fixed one-minute window per caller.

Who a caller is:

* without a token, the visitor's address (``core.ratelimit.client_ip``, the one
  rule every limiter reads), ``ANON_LIMIT`` a minute;
* with a Bearer token, that token (``TOKEN_LIMIT`` a minute) and also the
  address it came from, counted over all its tokens. The header is not checked
  here, so without the second count every made-up token would be a new
  allowance.

It fails open: a cache that is down or answers nothing lets the call through,
because a broken Redis must not take the API down with it.
"""

from __future__ import annotations

import hashlib
import logging
import time

from django.core.cache import cache
from django.http import JsonResponse

from core.ratelimit import client_ip

logger = logging.getLogger('morpheus.ratelimit')

WINDOW_SECONDS = 60


class RateLimitMiddleware:
    ANON_LIMIT = 100
    TOKEN_LIMIT = 600

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Only GraphQL and the agent API are counted here.
        if not request.path.startswith('/graphql') and not request.path.startswith('/api'):
            return self.get_response(request)

        address = client_ip(request)
        auth_header = request.headers.get('Authorization') or ''
        if auth_header.startswith('Bearer '):
            token = hashlib.sha256(auth_header[7:].strip().encode()).hexdigest()[:32]
            buckets = [
                (f'agent:{token}', self.TOKEN_LIMIT),
                (f'agent-ip:{address}', self.TOKEN_LIMIT),
            ]
        else:
            buckets = [(f'ip:{address}', self.ANON_LIMIT)]

        window = int(time.time() / WINDOW_SECONDS)
        for client_id, limit in buckets:
            if self._count(f'ratelimit:{client_id}:{window}') > limit:
                return JsonResponse(
                    {
                        'error': 'Rate limit exceeded.',
                        'code': 'RATE_LIMITED',
                        'retry_after': WINDOW_SECONDS,
                    },
                    status=429,
                    headers={'Retry-After': str(WINDOW_SECONDS)},
                )
        return self.get_response(request)

    @staticmethod
    def _count(key: str) -> int:
        """This call's number in the window; 0 when the cache cannot say."""
        try:
            try:
                count = cache.incr(key)
            except ValueError:  # no counter yet
                cache.set(key, 1, timeout=WINDOW_SECONDS * 2)
                count = 1
            return int(count or 0)
        except Exception as e:  # noqa: BLE001 — fail open on a cache outage
            logger.debug('api ratelimit fail-open: %s', e)
            return 0
