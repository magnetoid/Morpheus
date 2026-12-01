"""Merchant-tunable agent guardrails — the single read seam.

The config lives on the ``agent_core`` plugin (one "Agent guardrails" settings
panel). It is read *here* so that every enforcement site imports its guard from
**core** — both agent runtimes (``core/agents/runtime.py`` kill switch + daily
caps, ``core/assistant/runtime.py`` Linda kill switch) and the money-tool seams
(``catalog`` price change, ``orders`` refund). Nothing reaches into another
plugin's config directly — enforcement is plugin→core, never plugin→plugin.

Reading plugin config from core is boundary-legal: the ratchet forbids
``plugins.installed.*`` imports only; ``plugins.registry`` is already imported by
~14 other core modules (``core/embeddings.py``, ``core/templatetags/morph.py``,
``core/assistant/tools/*`` …).

**Cross-process freshness matters.** A plugin's ``_config_cache`` is per-process
and is only invalidated by ``set_config`` on the *same* instance. A celery worker
running an agent would otherwise never see a kill switch a merchant just flipped
from the web dashboard — the switch would be dead. So every read invalidates the
cache first: one small indexed query, negligible next to a provider call, and it
is exactly what makes the mid-run halt real rather than theatre.

Everything is **off by default** (``agents_paused`` False, every cap ``0`` =
unlimited), so an unconfigured store behaves exactly as before.
"""

from __future__ import annotations

import contextlib
import contextvars
import functools
import logging
from datetime import datetime

logger = logging.getLogger('morpheus.agents.guardrails')

# Shown to the merchant verbatim (dashboard buttons, Linda, background logs).
PAUSED_MESSAGE = 'AI is paused in Settings → Agent guardrails.'
CAP_MESSAGE = "AI has reached today's spend limit set in Agent guardrails."


class AIPaused(RuntimeError):
    """The merchant's agent guardrails refuse this call: AI is switched off, or
    today's spend cap is reached. The message is fit to show the merchant."""


def _read(key: str, default):
    """Read one agent_core config value, cross-process fresh. Fail-soft."""
    try:
        from plugins.registry import app_registry

        plugin = app_registry.get('agent_core')
        if plugin is None:
            return default
        plugin.invalidate_config_cache()
        return plugin.get_config_value(key, default)
    except Exception:  # noqa: BLE001 — a config glitch must never wedge agents on or off
        return default


def _num(key: str) -> float:
    """A numeric cap. Blank / unset / bad value / negative → 0.0 (= no cap)."""
    try:
        return max(0.0, float(_read(key, 0) or 0))
    except (TypeError, ValueError):
        return 0.0


# ── The knobs ──────────────────────────────────────────────────────────────


def agents_paused() -> bool:
    """The global kill switch. Fail-soft to NOT paused — a transient config
    error must never silently black out every agent."""
    return bool(_read('agents_paused', False))


def max_agent_runs_daily() -> int:
    """Hard ceiling on autonomous agent runs per calendar day. 0 = unlimited.
    Model-independent — the circuit breaker that fires even on unpriced models."""
    return int(_num('max_agent_runs_daily'))


def daily_spend_cap_usd() -> float:
    """Best-effort USD/day ceiling using estimated model pricing. 0 = off.
    Does NOT bound models with no known price (self-hosted / unpriced) — use the
    run cap for a hard limit there."""
    return _num('spend_cap_daily')


def max_price_change_pct() -> float:
    """Largest single price change (up or down) an agent may make, in percent.
    0 = no cap."""
    return _num('max_price_change_pct')


def max_refund_value() -> float:
    """Largest single refund an agent may issue, in store currency. 0 = no cap."""
    return _num('max_refund_value')


# ── Daily accumulators (over persisted AgentRun rows) ────────────────────────


def today_start() -> datetime:
    """Start of the current calendar day in the server's active timezone."""
    from django.utils import timezone

    return timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)


def _runs_today(exclude_id=None):
    from core.agents.models import AgentRun

    # Linda's turns are recorded as runs too (v0.88.0, for the dashboards), but
    # her tokens reach the spend cap from her replies (_assistant_usage_today)
    # and her turns are not Worker runs for the run cap — count her once.
    qs = AgentRun.objects.filter(started_at__gte=today_start()).exclude(agent_name='linda')
    if exclude_id is not None:
        from django.core.exceptions import ValidationError

        # The runtime passes its run id, which is the row's key only when the
        # caller keeps a row for the run. Any other id names no row.
        with contextlib.suppress(ValidationError, ValueError, TypeError):
            qs = qs.exclude(pk=exclude_id)
    return qs


def daily_run_count(exclude_id=None) -> int:
    return _runs_today(exclude_id).count()


def daily_spend_usd(exclude_id=None) -> float:
    """Summed estimated USD across today's runs. Priced per-model (price depends
    on a model-prefix match, so it can't be a plain SQL SUM)."""
    from core.agents.pricing import estimate_cost

    rows = _run_usage_today(exclude_id)
    rows += _assistant_usage_today()
    rows += _app_usage_today()
    rows += _outside_run_usage_today()
    return sum(
        estimate_cost(r['model'] or '', r['pt'] or 0, r['ct'] or 0, r.get('cached') or 0)
        for r in rows
    )


def _run_usage_today(exclude_id=None) -> list[dict]:
    """Today's runs as (model, tokens) rows. A run is priced by its own model,
    except one whose answers came from another model too (the fallback router's
    secondary): its row keeps the split in its metadata, and each share is
    priced by the model that answered (``core/agents/usage.py``)."""
    from django.db.models import Sum

    from core.agents.usage import USAGE_KEY

    runs = _runs_today(exclude_id)
    split = list(runs.filter(metadata__has_key=USAGE_KEY).values_list('pk', 'metadata'))
    rows = list(
        runs.exclude(pk__in=[pk for pk, _md in split])
        .values('model')
        .annotate(pt=Sum('prompt_tokens'), ct=Sum('completion_tokens'), cached=Sum('cached_tokens'))
    )
    for _pk, metadata in split:
        shares = metadata.get(USAGE_KEY) if isinstance(metadata, dict) else None
        for model, pair in (shares or {}).items() if isinstance(shares, dict) else ():
            try:
                rows.append({'model': str(model), 'pt': int(pair[0]), 'ct': int(pair[1])})
            except (TypeError, ValueError, IndexError):
                continue
    return rows


def _app_usage_today() -> list[dict]:
    """Model calls apps made today outside agent runs (the dashboard's AI buttons,
    the Pulse rewrite, classification), reported through ``AI_USAGE_TODAY``."""
    try:
        from core.hooks import MorpheusEvents, hook_registry

        rows = hook_registry.filter(MorpheusEvents.AI_USAGE_TODAY, [], since=today_start())
    except Exception:  # noqa: BLE001 — a broken reporter must not break the cap check
        return []
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict):
            out.append(
                {
                    'model': str(r.get('model') or ''),
                    'pt': int(r.get('pt') or 0),
                    'ct': int(r.get('ct') or 0),
                }
            )
    return out


def _assistant_usage_today() -> list[dict]:
    """Linda's token use today, recorded on her replies (her turns are not AgentRuns)."""
    try:
        from django.db.models import Sum

        from core.assistant.models import AssistantMessage

        return list(
            AssistantMessage.objects.filter(role='assistant', created_at__gte=today_start())
            .exclude(model='')
            .values('model')
            .annotate(
                pt=Sum('prompt_tokens'), ct=Sum('completion_tokens'), cached=Sum('cached_tokens')
            )
        )
    except Exception:  # noqa: BLE001 — a missing table must not lift the Worker's cap
        return []


def run_start_block_reason(exclude_id=None) -> str | None:
    """Reason a NEW agent run must be refused at start, or None to allow.

    Checked once per run (not per step): the daily totals barely move within a
    single run, and the spend query is a group-by aggregate. ``exclude_id`` is
    the current run's own row, which is already ``running`` in the table.
    """
    cap_runs = max_agent_runs_daily()
    if cap_runs and daily_run_count(exclude_id) >= cap_runs:
        return 'run_cap_exceeded'
    cap_usd = daily_spend_cap_usd()
    if cap_usd and daily_spend_usd(exclude_id) >= cap_usd:
        return 'spend_cap_exceeded'
    return None


# ── The provider-level guard (v0.113.0) ───────────────────────────────────────


def model_call_refusal() -> str:
    """Why a model call must not run now, or '' to allow. The run cap is left
    out: a button click or a nightly analysis is not an agent run."""
    if agents_paused():
        return PAUSED_MESSAGE
    cap = daily_spend_cap_usd()
    if cap and daily_spend_usd() >= cap:
        return CAP_MESSAGE
    return ''


# True while a call is already accounted for: inside the runtime's own provider
# call (the run checked its caps and stores its tokens on the AgentRun), or
# inside an outer guarded call (the fallback router calling a provider).
_accounted = contextvars.ContextVar('guardrails_accounted', default=False)


@contextlib.contextmanager
def run_scope():
    """Wrap the agent runtime's OWN provider calls. A model call a tool makes
    during the run is not inside this scope, so it is checked and counted."""
    token = _accounted.set(True)
    try:
        yield
    finally:
        _accounted.reset(token)


def guard_model_call(respond):
    """Wrap a provider's ``respond``: refuse when the guardrails say so, and
    record the tokens of a call nothing else accounts for."""

    @functools.wraps(respond)
    def wrapper(self, *args, **kwargs):
        if _accounted.get():
            return respond(self, *args, **kwargs)
        reason = model_call_refusal()
        if reason:
            raise AIPaused(reason)
        token = _accounted.set(True)
        try:
            resp = respond(self, *args, **kwargs)
        finally:
            _accounted.reset(token)
        record_model_usage(
            getattr(resp, 'model', '') or getattr(self, 'model', '') or '',
            getattr(resp, 'prompt_tokens', 0),
            getattr(resp, 'completion_tokens', 0),
        )
        return resp

    return wrapper


def record_model_usage(model: str, prompt_tokens: int, completion_tokens: int) -> None:
    """Add a call's tokens to today's row for its model. Never raises: losing a
    count is better than failing the call it describes."""
    pt, ct = int(prompt_tokens or 0), int(completion_tokens or 0)
    if not (pt or ct):
        return
    try:
        from django.db import IntegrityError, transaction
        from django.db.models import F

        from core.agents.models import ModelUsageDay

        day, name = today_start().date(), (model or '')[:100]

        def _add() -> int:
            return ModelUsageDay.objects.filter(day=day, model=name).update(
                prompt_tokens=F('prompt_tokens') + pt,
                completion_tokens=F('completion_tokens') + ct,
            )

        # Own savepoint: a failure here must not abort the caller's transaction.
        with transaction.atomic():
            if _add():
                return
            try:
                with transaction.atomic():
                    ModelUsageDay.objects.create(
                        day=day, model=name, prompt_tokens=pt, completion_tokens=ct
                    )
            except IntegrityError:  # another worker created today's row first
                _add()
    except Exception:  # noqa: BLE001
        logger.warning('guardrails: could not record model usage', exc_info=True)


def _outside_run_usage_today() -> list[dict]:
    try:
        from core.agents.models import ModelUsageDay

        return [
            {'model': r.model, 'pt': r.prompt_tokens, 'ct': r.completion_tokens}
            for r in ModelUsageDay.objects.filter(day=today_start().date())
        ]
    except Exception:  # noqa: BLE001 — a missing table must not lift the cap
        return []
