"""`Idempotency-Key` for API writes: a retry gets the first answer, and runs once.

A client that lost the connection cannot know whether its POST ran. It sends the
same request again with the same key, and for a day gets the stored answer back
(``Idempotency-Replayed: true``) instead of a second order.

- Only ``/graphql/`` and ``/v1/`` writes that carry the header.
- A key belongs to the caller: the Authorization header and the session cookie,
  hashed. A caller with neither cannot be told from the next one, so nothing is
  kept for them (an answer may hold someone's order).
- The same key with another path or body is a client mistake: 422.
- While the first request runs, a second one gets 409.
- Only a success is kept. An error, at HTTP or GraphQL level, can be retried.
- A cache that is down never blocks a request; it only loses this protection.
"""

from __future__ import annotations

import hashlib
import json

from django.core.cache import cache
from django.http import HttpResponse, JsonResponse

PATHS = ('/graphql/', '/v1/')
METHODS = frozenset({'POST', 'PUT', 'PATCH', 'DELETE'})
KEEP_S = 24 * 60 * 60
#: Longer than any request may run, so a killed worker frees the key.
RUNNING_S = 120
MAX_KEY = 255


def _digest(*parts: bytes) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, 'big'))
        digest.update(part)
    return digest.hexdigest()


def _caller(request) -> bytes:
    bearer = request.headers.get('Authorization') or ''
    session = getattr(getattr(request, 'session', None), 'session_key', None) or ''
    return f'{bearer}\n{session}'.encode() if bearer or session else b''


def _succeeded(response) -> bool:
    if getattr(response, 'streaming', False) or not 200 <= response.status_code < 300:
        return False
    if 'json' not in response.get('Content-Type', ''):
        return True
    try:
        body = json.loads(response.content or b'null')
    except ValueError:
        return True
    return not (isinstance(body, dict) and body.get('errors'))


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({'errors': [{'message': message}]}, status=status)


class IdempotencyMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        key = request.headers.get('Idempotency-Key') or ''
        if not key or request.method not in METHODS or not request.path.startswith(PATHS):
            return self.get_response(request)
        if len(key) > MAX_KEY:
            return _error(f'Idempotency-Key is longer than {MAX_KEY} characters.', 400)
        caller = _caller(request)
        if not caller:
            return self.get_response(request)

        slot = f'idemp:{_digest(caller, key.encode())}'
        what = _digest(request.method.encode(), request.get_full_path().encode(), request.body)
        claimed = cache.add(slot, {'what': what}, RUNNING_S)
        if not claimed:
            # None: the cache is down, or the entry just went. Run the request.
            held = cache.get(slot)
            if held:
                return self._answer(held, what)

        kept = False
        try:
            response = self.get_response(request)
            if claimed and _succeeded(response):
                cache.set(
                    slot,
                    {
                        'what': what,
                        'content': response.content,
                        'status': response.status_code,
                        'type': response.get('Content-Type', 'application/json'),
                    },
                    KEEP_S,
                )
                kept = True
            return response
        finally:
            if claimed and not kept:
                cache.delete(slot)

    @staticmethod
    def _answer(held: dict, what: str) -> HttpResponse:
        if held['what'] != what:
            return _error('This Idempotency-Key was used for a different request.', 422)
        if 'status' not in held:
            return _error('The first request with this Idempotency-Key is still running.', 409)
        response = HttpResponse(held['content'], status=held['status'], content_type=held['type'])
        response['Idempotency-Replayed'] = 'true'
        response['Cache-Control'] = 'no-store, private'
        return response
