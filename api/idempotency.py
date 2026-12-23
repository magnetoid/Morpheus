"""`Idempotency-Key` for API writes: a retry gets the first answer, and runs once.

A client that lost the connection cannot know whether its POST ran. It sends the
same request again with the same key, and for a day gets the stored answer back
(``Idempotency-Replayed: true``) instead of a second order.

- Only ``/graphql/`` mutations and ``/v1/`` writes that carry the header. A read
  is always run: its answer belongs to whoever may read it now.
- A key belongs to the caller: a valid API token, a shopper's customer or cart
  token, or the session, hashed. A caller
  with neither cannot be told from the next one, so nothing is kept for them (an
  answer may hold someone's order).
- The caller's access is checked again before an answer is given back, because a
  replay never reaches the view. A revoked token goes on to the view, which
  refuses it; one whose scopes changed, or a session whose person did, gets 403.
- The same key with another path or body is a client mistake: 422.
- While the first request runs, a second one gets 409.
- Only a success is kept. An error can be retried, whether it is an HTTP status, a
  GraphQL error, or a mutation's own ``errors`` / ``error`` / ``success: false``
  (a client that does not ask for those fields gets its failure replayed).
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


def _bearer_standing(token: str) -> str | None:
    """What this API token may do now, as text to compare; None when it is not valid."""
    from core.models import APIKey, hash_api_key

    key = APIKey.objects.filter(key_hash=hash_api_key(token), is_active=True).first()
    if key is not None:
        return f'key:{key.pk}:{sorted(map(str, key.scopes or []))}:{key.channel_id}'
    from plugins.installed.agent_mcp.scopes import find_entry_for_token, token_scopes
    from plugins.installed.agent_mcp.views import _api_keys

    if token not in _api_keys():
        return None
    return f'mcp:{sorted(token_scopes(find_entry_for_token(token), "graphql"))}'


_NO_TOKEN = object()


def _shopper(request):
    """A headless shopper's token names them before any guest cookie does (the view
    reads it after this middleware, and acts for the token, not the cookie).

    (caller, standing); None for a token that names nobody; _NO_TOKEN when none is sent.
    """
    if request.META.get('HTTP_X_CUSTOMER_TOKEN'):
        from core.auth import customer_tokens

        customer = customer_tokens.user_for(request.META['HTTP_X_CUSTOMER_TOKEN'])
        if customer is None:
            return None
        return f'customer\n{customer.pk}'.encode(), f'user:{customer.pk}:False:False'
    if request.META.get('HTTP_X_CART_TOKEN'):
        from plugins.installed.orders import cart_tokens

        cart_id = cart_tokens.header_cart_id(request)
        return None if cart_id is None else (f'cart\n{cart_id}'.encode(), 'guest')
    return _NO_TOKEN


def _caller(request) -> tuple[bytes, str] | None:
    """(who is asking, what they may do now), or None when nobody can tell."""
    header = request.headers.get('Authorization') or ''
    if header:
        scheme, _, token = header.partition(' ')
        token = token.strip()
        if scheme.lower() != 'bearer' or not token:
            return None
        standing = _bearer_standing(token)
        return None if standing is None else (f'bearer\n{token}'.encode(), standing)
    shopper = _shopper(request)
    if shopper is not _NO_TOKEN:
        return shopper
    session = getattr(getattr(request, 'session', None), 'session_key', None)
    if not session:
        return None
    user = getattr(request, 'user', None)
    standing = (
        f'user:{user.pk}:{user.is_staff}:{user.is_superuser}'
        if user is not None and user.is_authenticated
        else 'guest'
    )
    return f'session\n{session}'.encode(), standing


def _writes(request) -> bool:
    if not request.path.startswith('/graphql/'):
        return True
    from graphql import GraphQLError, OperationType, parse

    try:
        document = parse(json.loads(request.body)['query'])
    except (ValueError, KeyError, TypeError, GraphQLError):
        return False  # the view answers what is wrong with it
    return any(
        getattr(d, 'operation', None) is OperationType.MUTATION for d in document.definitions
    )


def _refused(payload) -> bool:
    """A mutation's own failure, in each shape the schema has (CartPayload.errors,
    ProductMutationResult.error, PaymentResult.success, SetTranslationResult.ok)."""
    return isinstance(payload, dict) and bool(
        payload.get('errors')
        or payload.get('error')
        or payload.get('success') is False
        or payload.get('ok') is False
    )


def _succeeded(response) -> bool:
    if getattr(response, 'streaming', False) or not 200 <= response.status_code < 300:
        return False
    if 'json' not in response.get('Content-Type', ''):
        return True
    try:
        body = json.loads(response.content or b'null')
    except ValueError:
        return True
    if not isinstance(body, dict):
        return True
    data = body.get('data')
    payloads = data.values() if isinstance(data, dict) else ()
    return not (body.get('errors') or any(map(_refused, payloads)))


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
        known = _caller(request)
        if known is None or not _writes(request):
            return self.get_response(request)

        caller, standing = known
        slot = f'idemp:{_digest(caller, key.encode())}'
        what = _digest(request.method.encode(), request.get_full_path().encode(), request.body)
        claimed = cache.add(slot, {'what': what, 'standing': standing}, RUNNING_S)
        if not claimed:
            # None: the cache is down, or the entry just went. Run the request.
            held = cache.get(slot)
            if held:
                return self._answer(held, what, standing)

        kept = False
        try:
            response = self.get_response(request)
            if claimed and _succeeded(response):
                cache.set(
                    slot,
                    {
                        'what': what,
                        'standing': standing,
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
    def _answer(held: dict, what: str, standing: str) -> HttpResponse:
        if held['standing'] != standing:
            return _error('What you may do has changed since this Idempotency-Key was used.', 403)
        if held['what'] != what:
            return _error('This Idempotency-Key was used for a different request.', 422)
        if 'status' not in held:
            return _error('The first request with this Idempotency-Key is still running.', 409)
        response = HttpResponse(held['content'], status=held['status'], content_type=held['type'])
        response['Idempotency-Replayed'] = 'true'
        response['Cache-Control'] = 'no-store, private'
        return response
