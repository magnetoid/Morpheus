"""Auto-split from the legacy admin_dashboard/views.py monolith."""

# Lazy imports inside the fail-soft tile blocks are intentional: a broken
# or missing optional plugin must not 500 the dashboard home page.
# ruff: noqa: PLC0415

from __future__ import annotations

import contextlib

from core.authz import require_capability, viewer
from morpheus.app.views import (
    HttpRequest,
    HttpResponse,
    redirect,
    render,
    staff_member_required,
)
from plugins.installed.admin_dashboard.navigation import url_capability
from plugins.installed.admin_dashboard.views_split._shared import (
    DATE_PRESETS,
    _resolve_date_range,
    logger,
)

_SYSTEM = 'system.read'

#: What each home panel takes to read (the shell's template names the panels).
_PANEL_CAPABILITY = {
    'recent_orders': 'orders.read',
    'sales_days': 'orders.read',
    'best_sellers': 'orders.read',
    'visit_sources': 'analytics.read',
}


#: The steps without which a store is not running.
_SETUP_ESSENTIAL = {'product', 'payments', 'order', 'ai', 'email', 'withdrawal_function'}


def _readable(items: list, can) -> list:
    return [it for it in items if can(it.get('capability') or _SYSTEM)]


@contextlib.contextmanager
def _safe_block(label: str):
    """Swallow any exception from a dashboard tile so one broken plugin
    doesn't 500 the home page — but log it with traceback so silent
    feature outages stop hiding.
    """
    try:
        yield
    except Exception as e:  # noqa: BLE001
        logger.warning('dashboard tile %s failed: %s', label, e, exc_info=True)


@staff_member_required
def dashboard_home(request: HttpRequest) -> HttpResponse:
    """Dashboard home: what waits today, then how the store is doing. Every
    row and tile is contributed by its owning plugin through filters (see
    core/hooks.py): DASHBOARD_TODAY (core/today.py, which Linda reads too),
    DASHBOARD_KPIS (metric row), DASHBOARD_HOME_PANELS (recent orders /
    sales per day / best sellers / visit sources / pulse / ai_summary) and DASHBOARD_SETUP_STEPS — so a
    disabled plugin's tile simply never renders and this view imports
    no plugin models. ACTIVITY_FEED feeds the activity column the same
    way.

    Every staff member opens it. While roles are enforced it shows what the
    person's role reads: each item names its ``capability``, and one that
    names none is for whoever reads the system.
    """
    from core import today
    from morpheus.core import MorpheusEvents, hook_registry

    can = viewer(request.user)
    waiting: list = []
    with _safe_block('home.today'):
        waiting = today.collect(request.user)
    date_range = _resolve_date_range(request)
    period = date_range.preset or 'custom'

    metrics: list = []
    with _safe_block('home.kpis'):
        metrics = hook_registry.filter(
            MorpheusEvents.DASHBOARD_KPIS, value=metrics, date_range=date_range
        )
        # A tile stays without its link for someone who may not open the report.
        metrics = [
            m if can(url_capability(m.get('url') or '')) else {**m, 'url': ''}
            for m in _readable(metrics, can)
        ]

    panels: dict = {}
    with _safe_block('home.panels'):
        panels = hook_registry.filter(
            MorpheusEvents.DASHBOARD_HOME_PANELS, value=panels, date_range=date_range
        )
    panels = {k: v for k, v in panels.items() if can(_PANEL_CAPABILITY.get(k, _SYSTEM))}
    ai_summary = panels.get('ai_summary') or {
        'agent_count': 0,
        'recent_runs': 0,
        'unread_insights': 0,
        'provider': '',
        'has_keys': False,
    }

    # Linda's daily briefing (core assistant — not a plugin, so a direct
    # core import is the right direction). None when the toggle is off,
    # nothing is generated yet, or the newest briefing is stale.
    briefing = None
    if can(_SYSTEM):
        with _safe_block('home.briefing'):
            from core.assistant.briefing import latest_briefing

            briefing = latest_briefing()

    setup_steps = _compute_setup_steps() if can('system.write') else []
    setup_done = sum(1 for s in setup_steps if s['done'])
    setup_total = len(setup_steps)
    # A store that can sell and has sold is set up; the name, logo and delivery steps
    # came later (v0.245.0) and must not bring the card back to it.
    needed = {s['key'] for s in setup_steps} & _SETUP_ESSENTIAL
    open_keys = {s['key'] for s in setup_steps if not s['done']}
    setup_all_done = setup_total > 0 and (not open_keys or not needed & open_keys)
    # Merchant can skip the first-run checklist even before it's complete.
    setup_dismissed = _setup_guide_dismissed()

    activity = _compute_activity_feed(limit=20, can=can)

    return render(
        request,
        'admin_dashboard/home.html',
        {
            'today': waiting,
            'today_label': _today_label(),
            'metrics': metrics,
            'can': {
                'system': can(_SYSTEM),
                'manage': can('system.write'),
                'orders': can('orders.read'),
                'ship': can('orders.write'),
            },
            'recent_orders': panels.get('recent_orders', []),
            'sales_days': panels.get('sales_days', []),
            'best_sellers': [
                row if can('catalog.write') else {**row, 'url': ''}
                for row in panels.get('best_sellers', [])
            ],
            'visit_sources': panels.get('visit_sources', []),
            'ai_summary': ai_summary,
            'setup_steps': setup_steps,
            'setup_done': setup_done,
            'setup_total': setup_total,
            'setup_all_done': setup_all_done,
            'setup_dismissed': setup_dismissed,
            'activity': activity,
            'briefing': briefing,
            'pulse': panels.get('pulse', []),
            'active_nav': 'home',
            'period': period,
            'date_range': date_range,
            'date_presets': DATE_PRESETS,
        },
    )


def _today_label() -> str:
    """The store's own day under the page title: "Sunday, 27 December"."""
    from core.i18n.dates import format_day
    from core.utils.site import store_today

    return format_day(store_today(), 'EEEE, d MMMM')


def _compute_activity_feed(limit: int = 20, can=None) -> list:
    """Recent platform events as a single chronological list.

    Assembled through the ``ACTIVITY_FEED`` filter (see core/hooks.py):
    each enabled plugin appends its own recent-event dicts — kind, label,
    hint, url, icon, when — so this view knows nothing about sibling
    plugins' models, and a disabled plugin's entries simply never appear.
    orders, agent_core, reviews, loyalty_points and crm all subscribe.
    Sorted newest first, capped at `limit`.
    """
    from morpheus.core import MorpheusEvents, hook_registry

    items: list[dict] = []
    with _safe_block('activity.feed'):
        items = hook_registry.filter(MorpheusEvents.ACTIVITY_FEED, value=items, limit=limit)
        # Drop entries with no timestamp and sort inside the safe block: a
        # contributed item with a missing/None `when` (open plugin contract)
        # must degrade to a hidden tile, never 500 the whole home page.
        items = [it for it in items if it.get('when') is not None]
        if can is not None:
            items = _readable(items, can)
        items.sort(key=lambda it: it['when'], reverse=True)
        items = items[:limit]
    return items


_SETUP_DISMISS_KEY = 'setup_guide_dismissed'


def _setup_guide_dismissed() -> bool:
    """True once a merchant has skipped the first-run setup checklist.

    Stored on the admin_dashboard plugin config (store-wide, no migration).
    """
    with _safe_block('setup.dismissed'):
        from plugins.registry import app_registry

        adm = app_registry.get('admin_dashboard')
        if adm is not None:
            return bool(adm.get_config_value(_SETUP_DISMISS_KEY, False))
    return False


@staff_member_required
@require_capability('system.write')
def setup_dismiss(request: HttpRequest) -> HttpResponse:
    """Skip the first-run 'Set up your store' checklist for good."""
    if request.method != 'POST':
        return redirect('/dashboard/')
    with _safe_block('setup.dismiss'):
        from plugins.registry import app_registry

        adm = app_registry.get('admin_dashboard')
        if adm is not None:
            adm.set_config(_SETUP_DISMISS_KEY, True)
    return redirect('/dashboard/')


def _compute_setup_steps() -> list:
    """Build the first-time merchant setup checklist.

    Steps are contributed through the ``DASHBOARD_SETUP_STEPS`` filter
    (catalog → first product, payments, shipping, orders → first order,
    ai_assistant → provider key), so a disabled plugin's step disappears.
    The store's name, its logo and the sending email are core settings no
    plugin owns, so they are added here.
    """
    from morpheus.core import MorpheusEvents, hook_registry

    steps: list = []
    with _safe_block('setup.store'):
        from core.brand import brand
        from core.models import StoreSettings

        row = StoreSettings.current()
        default_name = StoreSettings._meta.get_field('store_name').default
        named = bool(row and row.store_name.strip() and row.store_name != default_name)
        steps = [
            {
                'key': 'store',
                'label': 'Name your store',
                'hint': 'Its name and the email customers write to.',
                'url': '/dashboard/settings/general/',
                'done': bool(named and (row.contact_email or '').strip()),
            },
            {
                'key': 'logo',
                'label': 'Upload your logo',
                'hint': 'Shown in the shop, on invoices and in emails.',
                'url': '/dashboard/settings/general/',
                'done': bool(brand().logo_url),
            },
        ]
    with _safe_block('setup.steps'):
        steps = hook_registry.filter(MorpheusEvents.DASHBOARD_SETUP_STEPS, value=steps)
    # Done only when mail can actually leave: a sender address always has a
    # default, so checking DEFAULT_FROM_EMAIL reported done on stores that
    # delivered nothing.
    from core.email import smtp_configured

    steps.append(
        {
            'key': 'email',
            'label': 'Connect outgoing email',
            'hint': (
                'Without an SMTP server, sign-in codes and order emails are only '
                'logged, never delivered.'
            ),
            'url': '/dashboard/settings/notifications/',
            'done': smtp_configured(),
        }
    )
    return steps


# ── Orders ────────────────────────────────────────────────────────────────────
