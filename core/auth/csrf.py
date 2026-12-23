"""CSRF for endpoints that serve both API clients and the dashboard.

A JSON endpoint called by API clients with a Bearer token cannot carry a CSRF
token, so it was ``@csrf_exempt`` — and it also accepted a plain staff session,
which made it a target for a cross-site POST protected only by the browser's
SameSite default. The exemption belongs to the Bearer request, not to the URL:
with ``Authorization: Bearer`` the check is skipped (the token is the proof);
any other request goes through Django's normal CSRF check.

A headless shop's request is exempt the same way (R12, v0.234.0): one that carries
``X-Customer-Token`` or ``X-Cart-Token`` (a page on another site cannot send a custom
header without the store's CORS allowing it), and one that carries no session cookie,
which signs nobody in, so there is nothing for a forged request to ride on.
"""

from __future__ import annotations

from functools import wraps

from django.conf import settings
from django.views.decorators.csrf import csrf_exempt, csrf_protect

API_HEADERS = ('HTTP_X_CUSTOMER_TOKEN', 'HTTP_X_CART_TOKEN')


def _needs_no_csrf(request) -> bool:
    if request.META.get('HTTP_AUTHORIZATION', '').startswith('Bearer '):
        return True
    if any(request.META.get(h) for h in API_HEADERS):
        return True
    return settings.SESSION_COOKIE_NAME not in request.COOKIES


def csrf_exempt_for_bearer(view):
    exempt = csrf_exempt(view)
    protected = csrf_protect(view)

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if _needs_no_csrf(request):
            return exempt(request, *args, **kwargs)
        return protected(request, *args, **kwargs)

    # Django's CsrfViewMiddleware consults this flag on the view it dispatches
    # to; the inner decorators decide per request.
    wrapped.csrf_exempt = True
    return wrapped
