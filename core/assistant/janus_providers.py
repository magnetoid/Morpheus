"""Which provider and model a Janus turn is pinned to, and its backups.

A leaf of :mod:`core.assistant.janus_engine`, which re-exports every name here.
The functions in this file read each other here: a test that replaces one of them
for another patches this module, not the engine.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass

from django.core.cache import cache

from core.assistant import janus_settings

logger = logging.getLogger('morpheus.assistant.janus')


# Morpheus provider name → (Janus ``--provider`` id, API-key env var, base-URL env
# var), from janus_cli/auth.py's ProviderConfig table. Janus's ``auto`` routes to
# OpenRouter whenever OPENAI_API_KEY is set, and it never sees a key that lives
# in the dashboard rather than the environment. Production had both at once: the
# active provider was DeepSeek with its key in the dashboard, so every turn went
# to the wrong provider with the wrong key.
_JANUS_PROVIDERS = {
    'openai': ('openai-api', 'OPENAI_API_KEY', 'OPENAI_BASE_URL'),
    'anthropic': ('anthropic', 'ANTHROPIC_API_KEY', 'ANTHROPIC_BASE_URL'),
    'gemini': ('gemini', 'GEMINI_API_KEY', 'GEMINI_BASE_URL'),
    'deepseek': ('deepseek', 'DEEPSEEK_API_KEY', 'DEEPSEEK_BASE_URL'),
    'grok': ('xai', 'XAI_API_KEY', 'XAI_BASE_URL'),
    'qwen': ('alibaba', 'DASHSCOPE_API_KEY', 'DASHSCOPE_BASE_URL'),
    'openrouter': ('openrouter', 'OPENROUTER_API_KEY', 'OPENROUTER_BASE_URL'),
}


def pinnable_providers() -> tuple[str, ...]:
    """Morpheus provider names Janus can be pinned to (Settings → AI → Janus)."""
    return tuple(_JANUS_PROVIDERS)


_PROVIDER_LABELS = {
    'openai': 'OpenAI',
    'anthropic': 'Anthropic',
    'gemini': 'Gemini',
    'deepseek': 'DeepSeek',
    'grok': 'Grok',
    'qwen': 'Qwen Cloud',
    'openrouter': 'OpenRouter',
}


def _configured(name: str):
    """(Janus spec, provider config) for a provider Janus can run that has a key."""
    spec = _JANUS_PROVIDERS.get(name)
    if spec is None:
        return None
    try:
        from core.agents.provider_registry import get_provider_config

        cfg = get_provider_config(name)
    except Exception:  # noqa: BLE001 — an unreadable provider is simply not offered
        return None
    return (spec, cfg) if cfg.api_key and cfg.model else None


def selectable_providers() -> list[dict[str, str]]:
    """Providers a message can be sent to: Janus runs them, they have a key, and
    their model is priced — an unpriced model would escape the daily spend cap."""
    from core.agents.pricing import is_priced

    out = []
    for name in _JANUS_PROVIDERS:
        found = _configured(name)
        if found is None or not is_priced(found[1].model):
            continue
        model = found[1].model
        out.append(
            {'name': name, 'model': model, 'label': f'{_PROVIDER_LABELS.get(name, name)} · {model}'}
        )
    return out


@dataclass(frozen=True, slots=True)
class Link:
    """One provider of a turn's chain, with what Janus needs to run on it."""

    name: str
    model: str
    api_key: str
    base_url: str = ''

    @property
    def janus_id(self) -> str:
        return _JANUS_PROVIDERS[self.name][0]

    @property
    def label(self) -> str:
        return _PROVIDER_LABELS.get(self.name, self.name)

    @property
    def args(self) -> list[str]:
        return ['--provider', self.janus_id, *(['-m', self.model] if self.model else [])]

    @property
    def env(self) -> dict[str, str]:
        _, key_var, base_var = _JANUS_PROVIDERS[self.name]
        return {key_var: self.api_key, **({base_var: self.base_url} if self.base_url else {})}


class UnsupportedProvider(Exception):
    """The store's AI provider is one Janus has no name for. ``str()`` is the provider."""


def _chosen(choice: str = '') -> tuple[Link, bool]:
    """The provider this turn should run on, and whether the message itself named it.

    The one picked in the composer (when it is one of :func:`selectable_providers`),
    else the one pinned on Settings → AI → Janus, else the store's active provider.
    """
    if choice and choice in {p['name'] for p in selectable_providers()}:
        found = _configured(choice)
        if found is not None:
            cfg = found[1]
            return Link(choice, cfg.model, cfg.api_key, cfg.base_url), True
    custom = janus_settings.custom_provider()
    if custom is not None:
        return Link(
            custom['provider'], custom['model'], custom['api_key'], custom['base_url']
        ), False
    from core.agents.provider_registry import get_active_provider_name, get_provider_config

    name = get_active_provider_name()
    cfg = get_provider_config(name)
    return Link(name, cfg.model, cfg.api_key, cfg.base_url), False


def _countable(model: str) -> bool:
    """Whether a backup may run ``model``: one without a known price would escape the
    daily spend cap, so it is left out only on a store that has set a cap."""
    from core.agents.guardrails import daily_spend_cap_usd
    from core.agents.pricing import is_priced

    return is_priced(model) or not daily_spend_cap_usd()


def _backups(main: str) -> list[Link]:
    """The providers to turn to after ``main``: the ones the merchant ticked, in order,
    then (Settings → AI → Janus, on by default) every other one that has a key."""
    names = list(janus_settings.fallback_providers())
    if janus_settings.auto_fallback():
        names += [n for n in _JANUS_PROVIDERS if n not in names]
    links = []
    for name in dict.fromkeys(names):
        found = _configured(name) if name != main else None
        if found is not None and _countable(found[1].model):
            links.append(Link(name, found[1].model, found[1].api_key, found[1].base_url))
    return links


def provider_chain(choice: str = '') -> list[Link]:
    """The providers a turn may run on, first to last.

    A provider with no key, or one Janus cannot run, is passed over when another can
    take the turn. One that just failed for a reason that lasts (:func:`rest`) goes to
    the end, so each message does not pay for the same refusal again; the one picked
    for this message is still asked first.

    Empty when no provider has a key: Janus then resolves one itself. Raises
    :class:`UnsupportedProvider` when the store's provider is not one of Janus's and
    nothing can stand in, because Janus's own ``auto`` would pick a model from whatever
    keys the container holds, one the store did not choose and may not have priced.
    """
    try:
        first, picked = _chosen(choice)
    except Exception:  # noqa: BLE001 — fall back to Janus's own resolution
        logger.warning('janus: provider config unavailable; Janus will auto-select', exc_info=True)
        return []
    backups = _backups(first.name)
    runs = first.name in _JANUS_PROVIDERS
    if not backups and not runs:
        raise UnsupportedProvider(first.name)
    if not (runs and first.api_key):
        logger.warning('janus: provider %r has no key or cannot run Linda', first.name)
        return sorted(backups, key=is_resting)
    if picked:
        return [first, *sorted(backups, key=is_resting)]
    return sorted([first, *backups], key=is_resting)


def _fallback_wiring(links: list[Link]) -> tuple[list[dict[str, str]], dict[str, str]]:
    """Janus's ``fallback_providers`` entries for ``links``, and their keys.

    Janus switches to the next one when a provider fails a call (no credit, a refused
    key, a rate limit, an outage), within the same answer. Keys stored in the dashboard
    never reach Janus's own environment, so each travels with the turn.
    """
    env: dict[str, str] = {}
    for link in links:
        env.update(link.env)
    return [{'provider': link.janus_id, 'model': link.model} for link in links], env


def _provider_wiring(choice: str = '') -> tuple[list[str], dict[str, str]]:
    """CLI args + env that pin Janus to the first provider of the chain."""
    chain = provider_chain(choice)
    return (chain[0].args, chain[0].env) if chain else ([], {})


# ── providers that just failed ───────────────────────────────────────────────

#: HTTP status → (seconds to ask the others first, what the merchant is told).
#: Everything else (a timeout, a 5xx) may be over by the next message.
_LASTING = {
    401: (600, 'the key was refused'),
    402: (600, 'the account has no credit left'),
    403: (600, 'the key may not use this model'),
    404: (600, 'the model was not found'),
    429: (60, 'the rate limit was reached'),
}
COULD_NOT_START = 0
_START_FAILED = (600, 'Linda could not start with it')


def _rest_key(link: Link) -> str:
    # The key and model are part of it: saving a new key or model clears the rest.
    seed = f'{link.name}|{link.api_key}|{link.model}'
    return f'janus:resting:{hashlib.sha256(seed.encode()).hexdigest()[:32]}'


def is_resting(link: Link) -> bool:
    try:
        return bool(cache.get(_rest_key(link)))
    except Exception:  # noqa: BLE001 — without the cache every provider is simply tried
        return False


def why(status: int | None) -> str:
    """What a failure means, in the merchant's words."""
    return (_START_FAILED if status == COULD_NOT_START else _LASTING.get(status, (0, '')))[1] or (
        'it did not answer'
    )


def rest(link: Link, status: int | None) -> None:
    """Ask the other providers first for a while, and tell the store's staff once.

    Without the notice a backup hides the failure: the store pays for a second
    provider while the first one's key is dead.
    """
    seconds = (_START_FAILED if status == COULD_NOT_START else _LASTING.get(status, (0, '')))[0]
    if not seconds or is_resting(link):
        return
    try:
        cache.set(_rest_key(link), True, seconds)
    except Exception:  # noqa: BLE001 — see is_resting
        logger.debug('janus: could not note a failed provider', exc_info=True)
    logger.warning('janus: %s (%s) failed: %s', link.name, link.model, why(status))
    if status == 429:
        return
    from core.staff_alerts import tell_staff

    tell_staff(
        'agents.provider_failed',
        f'{link.label} is not answering Linda',
        f'{link.model}: {why(status)}. Linda uses your other AI providers meanwhile, '
        'if they have a key.',
        url='/dashboard/settings/ai/',
        subject=link.name,
    )
