"""Merchant settings for Linda's engine (Janus), read cross-process fresh.

The merchant edits these on Settings → AI → Janus (the ``janus`` app). The engine
and the turn runtime read them here, through the app registry, so core never
imports the app — the same inversion ``core/agents/guardrails.py`` uses. Each
read invalidates the app's per-process config cache first: a Celery worker or a
second gunicorn worker would otherwise keep serving a value the merchant already
changed in another process.

Everything fails soft to the built-in default. A broken settings read must never
switch Linda off, and must never widen anything: the one widening input, a
custom provider, only applies when its provider, model and key are all valid.
"""

from __future__ import annotations

from typing import Any

APP = 'janus'

#: Hard bounds. Five minutes per message at most: the chat shows each step while
#: Linda works (core/assistant/activity.py), so a long job is visible rather than
#: a silent wait, and anything bigger belongs to a background Worker.
MAX_TURN_TIMEOUT_S = 300
MIN_TURN_TIMEOUT_S = 10
MAX_TOOL_TURNS = 60
MAX_EXTRA_INSTRUCTIONS = 4000

#: Options taken over from Janus desktop (v0.215.0). Each default is what Linda did
#: before the option existed, and the lower memory limits are Janus's own: below
#: them she would refuse new notes on a store that already has some.
DEFAULT_API_RETRIES, MAX_API_RETRIES = 1, 3
#: Janus will not run a model it believes holds less than this.
MIN_CONTEXT_LENGTH, MAX_CONTEXT_LENGTH = 64_000, 2_000_000
DEFAULT_COMPRESS_AT, MIN_COMPRESS_AT, MAX_COMPRESS_AT = 50, 30, 90
#: A chat whose last model call read more than this starts a new session with a recap.
#: A call is about 5,000 tokens before anything is said; the rest is old results.
DEFAULT_FRESH_START_TOKENS, MIN_FRESH_START_TOKENS = 20_000, 10_000
MAX_FRESH_START_TOKENS = 1_000_000
DEFAULT_MEMORY_CHARS, MAX_MEMORY_CHARS = 2200, 10_000
DEFAULT_PROFILE_CHARS, MAX_PROFILE_CHARS = 1375, 5000


def _read(key: str, default: Any) -> Any:
    try:
        from plugins.registry import app_registry

        app = app_registry.get(APP)
        if app is None:
            return default
        app.invalidate_config_cache()
        value = app.get_config_value(key, default)
        return default if value is None else value
    except Exception:  # noqa: BLE001 — settings trouble must not wedge Linda
        return default


def _int(key: str, default: int, low: int, high: int) -> int:
    try:
        return min(high, max(low, int(_read(key, default))))
    except (TypeError, ValueError):
        return default


def engine_enabled() -> bool:
    return bool(_read('enabled', True))


def max_tool_turns(default: int) -> int:
    return _int('max_tool_turns', default, 1, MAX_TOOL_TURNS)


def turn_timeout_s(default: int) -> int:
    return _int('turn_timeout_s', default, MIN_TURN_TIMEOUT_S, MAX_TURN_TIMEOUT_S)


def extra_instructions() -> str:
    return str(_read('extra_instructions', '') or '').strip()[:MAX_EXTRA_INSTRUCTIONS]


def bundled_skills_enabled() -> bool:
    return bool(_read('bundled_skills', True))


#: Janus ``agent.reasoning_effort`` values offered to the merchant. The provider's
#: own default for a reasoning model is "high", which measured ~7s per tool step.
REASONING_EFFORTS = ('low', 'medium', 'high')
DEFAULT_REASONING_EFFORT = 'low'


def reasoning_effort() -> str:
    value = str(_read('reasoning_effort', DEFAULT_REASONING_EFFORT) or '')
    return value if value in REASONING_EFFORTS else DEFAULT_REASONING_EFFORT


#: How Linda writes: the value, its label on the page, and what the prompt says.
#: Janus's own personalities only fill the system prompt, which Morpheus writes, so
#: the styles live here and say nothing about what she may do.
ANSWER_STYLES = {
    'standard': ('Standard', ''),
    'brief': ('Brief', 'Keep answers short: the result first, then only what is needed.'),
    'detailed': ('Detailed', 'Explain your reasoning and give the figures behind each answer.'),
    'friendly': ('Friendly', 'Write warmly and informally, as a helpful colleague would.'),
    'formal': ('Formal', 'Write formally and politely, without jokes or emoji.'),
}


def answer_style() -> str:
    """The sentence the prompt carries for the merchant's chosen style, or ''."""
    return ANSWER_STYLES.get(str(_read('answer_style', 'standard')), ('', ''))[1]


def api_retries() -> int:
    """Times Janus asks the model in all before it gives up on a call."""
    return _int('api_retries', DEFAULT_API_RETRIES, 1, MAX_API_RETRIES)


def context_length() -> int:
    """The model's context window in tokens, or 0 to let Janus work it out."""
    if _int('context_length', 0, 0, MAX_CONTEXT_LENGTH) == 0:
        return 0
    return _int('context_length', 0, MIN_CONTEXT_LENGTH, MAX_CONTEXT_LENGTH)


def compress_at_percent() -> int:
    """How full the context window gets before older messages are summarised."""
    return _int('compress_at_percent', DEFAULT_COMPRESS_AT, MIN_COMPRESS_AT, MAX_COMPRESS_AT)


def fresh_start_tokens() -> int:
    """How much a chat may send with each step before it starts over; 0 is never."""
    if _int('fresh_start_tokens', DEFAULT_FRESH_START_TOKENS, 0, MAX_FRESH_START_TOKENS) == 0:
        return 0
    return _int(
        'fresh_start_tokens',
        DEFAULT_FRESH_START_TOKENS,
        MIN_FRESH_START_TOKENS,
        MAX_FRESH_START_TOKENS,
    )


def memory_chars() -> int:
    return _int('memory_chars', DEFAULT_MEMORY_CHARS, DEFAULT_MEMORY_CHARS, MAX_MEMORY_CHARS)


def profile_chars() -> int:
    return _int('profile_chars', DEFAULT_PROFILE_CHARS, DEFAULT_PROFILE_CHARS, MAX_PROFILE_CHARS)


def learning_enabled() -> bool:
    """Whether Janus keeps what it learns (core/assistant/janus_learning.py)."""
    return bool(_read('learning', True))


def email_unseen_answers() -> bool:
    """Whether an answer of Linda's left unseen is emailed to whoever asked."""
    return bool(_read('email_unseen_answers', False))


def web_search_enabled() -> bool:
    """Whether Linda may search the web. Her queries go to a public search engine."""
    return bool(_read('web_search', True))


#: Janus ``tools.tool_search.enabled`` values offered to the merchant. Janus's own
#: ``auto`` is not one: it sizes the model's context from OpenRouter's catalogue,
#: so the tool list a turn got changed with whether openrouter.ai answered.
TOOL_SEARCH_MODES = ('off', 'on')
#: 'on' since v0.204.0. Sent with every model call, the store tools' descriptions
#: were about 33,000 tokens of a 42,000-token call on Montenegro (2026-12-04).
DEFAULT_TOOL_SEARCH = 'on'


def tool_search_enabled() -> bool:
    """Whether store tools load on request (Janus's tool search) instead of being
    sent with every model call."""
    return str(_read('tool_search', DEFAULT_TOOL_SEARCH) or '') == 'on'


def fallback_providers() -> list[str]:
    """Backup providers, in order, for when the main one fails (provider names).

    The engine keeps only the ones Janus can run that have a key and a priced
    model (:func:`core.assistant.janus_engine._fallback_wiring`).
    """
    value = _read('fallback_providers', [])
    if not isinstance(value, list):
        return []
    return [str(v) for v in value if isinstance(v, str)][:5]


def auto_fallback() -> bool:
    """Whether every provider with a key stands in when the chosen one fails, after
    the ones ticked in :func:`fallback_providers`."""
    return bool(_read('auto_fallback', True))


def custom_provider() -> dict[str, str] | None:
    """The merchant's pinned provider for Janus, or None to use the store's AI provider."""
    if _read('model_source', 'store') != 'custom':
        return None
    provider = str(_read('provider', '') or '')
    model = str(_read('model', '') or '').strip()
    api_key = str(_read('api_key', '') or '').strip()
    from core.assistant.janus_engine import pinnable_providers

    if provider not in pinnable_providers() or not model or not api_key:
        return None
    return {
        'provider': provider,
        'model': model,
        'api_key': api_key,
        'base_url': str(_read('base_url', '') or '').strip(),
    }
