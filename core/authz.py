"""The authorization seam — one place that answers "may this user do X?".

Why this lives in core
----------------------
The *answer* comes from the `rbac` app (roles, bindings, channel scoping); the
*question* is asked by the dashboard, GraphQL resolvers, and anything else that
performs a sensitive action. Wiring those together with a direct import would
be a plugin→plugin dependency — the thing `scripts/check_plugin_boundary.py`
exists to stop. So core owns the seam, rbac subscribes to it, and a deployment
without rbac degrades to the historical behaviour instead of breaking.

Same shape as `core/pricing.py:apply_price_filter` and the
`AGENT_SYSTEM_PROMPT` seam: core fires, a plugin answers, absence is safe.

Fail-open, on purpose
---------------------
If nothing answers the filter — rbac absent, disabled, or mid-boot — this
returns the pre-RBAC behaviour: staff pass, everyone else doesn't. An
authorization layer that fails *closed* on its own absence would lock every
merchant out of their own dashboard the first time the app hiccups. Denial is
opt-in and explicit (see `enforcement_mode`), never an accident.
"""

from __future__ import annotations

import logging

logger = logging.getLogger('morpheus.authz')

# Enforcement modes, least to most strict.
#   off     — do not check at all (the seam is inert; zero overhead)
#   log     — check, record what WOULD be denied, allow it anyway  ← default
#   enforce — check, and actually deny
MODE_OFF = 'off'
MODE_LOG = 'log'
MODE_ENFORCE = 'enforce'
_MODES = (MODE_OFF, MODE_LOG, MODE_ENFORCE)

_DEFAULT_MODE = MODE_LOG


def enforcement_mode() -> str:
    """Read the merchant's enforcement setting, fresh.

    Read through the registry (`plugins.registry`, not `plugins.installed.*`) —
    the same route `core/agents/guardrails.py` uses for agent_core's config, and
    the only one the core-boundary ratchet permits.

    The cache is invalidated before the read for the reason documented in
    CLAUDE.md: a plugin's `_config_cache` is per-process, so a celery worker
    would otherwise never see a mode a merchant just flipped in the dashboard.
    One indexed query is cheap next to the request it guards.
    """
    try:
        from plugins.registry import app_registry

        plugin = app_registry.get('rbac')
        if plugin is None:
            return _DEFAULT_MODE
        # Once per request: a dashboard page asks from its gate, its menu and each
        # gated card. The answer is kept beside the settings dict it was read
        # from, so a save in this request (which drops that dict) is seen at once.
        from core.errors.context import current_request

        request = current_request.get()
        memo = getattr(request, '_morph_authz_mode', None) if request is not None else None
        if memo is not None and memo[0] is not None and memo[0] is plugin._config_cache:
            return memo[1]
        plugin.invalidate_config_cache()
        mode = str(plugin.get_config_value('enforcement_mode', _DEFAULT_MODE) or '').strip()
        mode = mode if mode in _MODES else _DEFAULT_MODE
        cfg = plugin._config_cache  # None if another thread dropped it meanwhile: keep nothing
        if request is not None and cfg is not None:
            request._morph_authz_mode = (cfg, mode)
        return mode
    except Exception:  # noqa: BLE001 — a config hiccup must never deny a request
        logger.debug('authz: enforcement_mode lookup failed; using default', exc_info=True)
        return _DEFAULT_MODE


def has_capability(user, capability: str, *, channel=None) -> bool:
    """True if `user` holds `capability` (optionally on `channel`).

    Superusers always pass — the escape hatch that makes a misconfigured role
    recoverable without a shell.

    Everyone else is decided by whoever answers `AUTHZ_CAPABILITY_CHECK`. The
    filter carries `value=None` meaning "nobody has answered yet"; a subscriber
    returns True or False. `None` surviving the filter means no authority is
    installed, so we fall back to `is_staff`.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True

    try:
        from core.hooks import MorpheusEvents, hook_registry

        answer = hook_registry.filter(
            MorpheusEvents.AUTHZ_CAPABILITY_CHECK,
            value=None,
            user=user,
            capability=capability,
            channel=channel,
        )
    except Exception:  # noqa: BLE001 — see module docstring: never fail closed by accident
        logger.warning('authz: capability check errored for %s; falling back', capability)
        answer = None

    if answer is None:
        return bool(getattr(user, 'is_staff', False))
    return bool(answer)


def check(user, capability: str, *, channel=None, target: str = '') -> bool:
    """Run a capability check under the current enforcement mode.

    Returns True when the caller may proceed. In `log` mode a *failed* check
    still returns True — but records the would-be denial, which is the whole
    point: the merchant gets a list of what enforcement would break before it
    breaks anything.
    """
    mode = enforcement_mode()
    if mode == MODE_OFF:
        return True

    allowed = has_capability(user, capability, channel=channel)
    if allowed:
        return True

    _audit_denial(user, capability, target=target, enforced=(mode == MODE_ENFORCE))
    return mode != MODE_ENFORCE


def viewer(user):
    """``can(capability)`` for a page that shows a person only what they may open.

    Only ``enforce`` hides, like ``require_capability`` only then denies, and nothing is
    noted: leaving a tile out is no attempt. The mode is read once and each capability
    once, so a menu of a hundred entries costs a handful of queries.
    """
    if enforcement_mode() != MODE_ENFORCE:
        return lambda capability: True
    known: dict[str, bool] = {}

    def can(capability: str) -> bool:
        if not capability:
            return True
        if capability not in known:
            # 'a|b' is a view that opens for either.
            known[capability] = any(has_capability(user, c) for c in capability.split('|'))
        return known[capability]

    return can


def _recorded_today(user, capability: str) -> bool:
    """Whether "log only" already noted this person and capability today.

    One page can ask several times and a busy day asked thousands, which buried the
    list it is meant to give. A cache that is down records every one, as before.
    """
    from django.core.cache import cache
    from django.utils import timezone

    key = f'authz:would_deny:{getattr(user, "pk", None)}:{capability}:{timezone.localdate()}'
    try:
        return not cache.add(key, 1, 24 * 60 * 60) and cache.get(key) is not None
    except Exception:  # noqa: BLE001 — noting a denial must never break the request
        return False


def _audit_denial(user, capability: str, *, target: str, enforced: bool) -> None:
    """Record a denial (or a would-be denial) — never raise from the audit path."""
    if not enforced and _recorded_today(user, capability):
        return
    verb = 'denied' if enforced else 'would deny'
    logger.warning(
        'authz: %s %s for user=%s capability=%s target=%s',
        verb,
        'request' if enforced else '(log-only)',
        getattr(user, 'pk', None),
        capability,
        target or '-',
    )
    try:
        from core.audit import record

        record(
            event_type='authz.denied' if enforced else 'authz.would_deny',
            actor=user,
            target=target or capability,
            metadata={'capability': capability, 'enforced': enforced},
            severity='warning' if enforced else 'info',
        )
    except Exception:  # noqa: BLE001 — auditing must not break the request
        logger.debug('authz: audit record failed', exc_info=True)


def require_capability(capability: str, *, channel=None):
    """View decorator: gate a view on one capability.

    Stacks *under* the existing auth decorator, so the login/staff check still
    runs first::

        @staff_member_required
        @require_capability('orders.refund')
        def order_refund(request, order_id): ...

    In `enforce` mode a failed check returns 403 (HTML) or a JSON error for an
    AJAX/JSON request — the dashboard's fetch endpoints must return JSON on
    failure too, or the JS reports a false success (see CLAUDE.md).
    """
    from functools import wraps

    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if check(
                getattr(request, 'user', None),
                capability,
                channel=getattr(request, 'channel', None) if channel is None else channel,
                target=request.path,
            ):
                return view(request, *args, **kwargs)
            return _forbidden(request, capability)

        wrapped.required_capability = capability  # introspectable by tests + tooling
        return wrapped

    return decorator


def enforce(request, capability: str):
    """Imperative form of `require_capability`, for a view that READS with one
    capability and WRITES with another.

    Several dashboard screens serve a list on GET and a mutation on POST from a
    single function. Decorating such a view can only express one capability, so
    it either locks a viewer out of a page they may read or lets them write
    with a read capability. Use the decorator for the read, and this at the top
    of the POST branch for the write::

        @staff_member_required
        @require_capability('seo.read')
        def redirects_page(request):
            if request.method == 'POST':
                if (denied := enforce(request, 'seo.write')) is not None:
                    return denied

    Returns None when allowed, or the same 403 response the decorator would.
    """
    if check(
        getattr(request, 'user', None),
        capability,
        channel=getattr(request, 'channel', None),
        target=request.path,
    ):
        return None
    return _forbidden(request, capability)


def _forbidden(request, capability: str):
    from django.http import HttpResponseForbidden, JsonResponse
    from django.template.loader import render_to_string

    wants_json = request.headers.get(
        'x-requested-with'
    ) == 'XMLHttpRequest' or 'application/json' in (request.headers.get('accept', '') or '')
    if wants_json:
        return JsonResponse(
            {'ok': False, 'error': f'You do not have permission to do this ({capability}).'},
            status=403,
        )
    return HttpResponseForbidden(render_to_string('403_role.html', {'capability': capability}))
