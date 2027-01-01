"""Approximate token → USD cost estimation for dashboard display (NOT billing).

Prices are per 1,000,000 tokens as ``(input, output)`` USD, from each provider's
public pricing, with a third figure where the provider charges less for a prompt
token it served from its cache. Model names vary by suffix/date, so matching is longest-prefix /
substring. Unknown models estimate 0.0 (the UI shows "—"). Update as prices move.
"""

from __future__ import annotations

# (input_per_1M, output_per_1M[, cache_read_per_1M]) in USD. A model without the
# third figure prices a cached prompt token as fresh input.
_PRICES: dict[str, tuple[float, ...]] = {
    'gpt-4o-mini': (0.15, 0.60),
    'gpt-4o': (2.50, 10.00),
    'gpt-4.1-mini': (0.40, 1.60),
    'gpt-4.1': (2.00, 8.00),
    'o4-mini': (1.10, 4.40),
    'claude-3-5-haiku': (0.80, 4.00),
    'claude-3-5-sonnet': (3.00, 15.00),
    'claude-3-7-sonnet': (3.00, 15.00),
    'claude-sonnet-4': (3.00, 15.00),
    'claude-opus-4': (15.00, 75.00),
    'claude-3-opus': (15.00, 75.00),
    # Anthropic's price list, 2026-12-10. Without 4-5 to 4-8 here they matched
    # 'claude-opus-4' at three times their price; the 5 family matched nothing, so
    # Linda's model picker and backups left it out.
    'claude-opus-4-5': (5.00, 25.00, 0.50),
    'claude-opus-4-6': (5.00, 25.00, 0.50),
    'claude-opus-4-7': (5.00, 25.00, 0.50),
    'claude-opus-4-8': (5.00, 25.00, 0.50),
    'claude-haiku-4-5': (1.00, 5.00, 0.10),
    'claude-sonnet-5': (2.00, 10.00, 0.20),
    'claude-sonnet-5-5': (2.00, 10.00, 0.10),
    'claude-sonnet-5-6': (2.00, 10.00, 0.10),
    'claude-opus-5': (5.00, 25.00, 0.50),
    'claude-opus-5-5': (4.00, 20.00, 0.20),
    'claude-opus-5-6': (4.00, 20.00, 0.20),
    # Up to 100,000 tokens in one prompt, which Linda's calls stay well under.
    'claude-haiku-5-5': (0.10, 0.50, 0.01),
    'claude-fable-5': (10.00, 50.00, 1.00),
    'claude-fable-5-1': (10.00, 50.00, 0.25),
    'claude-fable-5-2': (8.00, 40.00, 0.20),
    'gemini-2.0-flash': (0.10, 0.40),
    'gemini-1.5-pro': (1.25, 5.00),
    'grok-4': (5.00, 15.00),
    # docs.grok.com/docs/models, 2027-01-01, for a prompt under 200,000 tokens. Without
    # them they matched 'grok-4', and a chat served mostly from the cache showed five
    # times its price.
    'grok-4.3': (1.25, 2.50, 0.20),
    'grok-4.5': (2.00, 6.00, 0.30),
    'grok-4.6': (2.00, 6.00, 0.50),
    'grok-4.7': (2.00, 6.00, 0.50),
    'grok-2': (2.00, 10.00),
    'deepseek-chat': (0.27, 1.10),
    'deepseek-reasoner': (0.55, 2.19),
    # The production model, at DeepSeek's peak-hour price (api-docs.deepseek.com,
    # 2026-12-01): a fresh input token, an output token, an input token from its
    # cache. Off-peak is half; the estimate keeps the peak price, so the spend cap
    # trips early rather than late. An UNPRICED model estimates $0.00, which
    # silently neuters the merchant's daily `spend_cap_daily` guardrail (it can
    # never trip, leaving only the model-independent run-count cap). Any model
    # this deployment can actually reach belongs in this table — `is_priced()`
    # reports the gap.
    'deepseek-v4-pro': (1.32, 3.96, 0.044),
    # Defaults of the hermes and moonshot providers (core/agents/provider_registry.py).
    # APPROXIMATE: an unpriced default drops the
    # provider from Linda's model picker and backup list without a word, and
    # the spend cap sees $0 for it. Correct when the real price is known.
    'hermes-3-llama-3-1-405b': (0.80, 0.80),
    'kimi-latest': (1.00, 3.00),
    # Qwen Cloud, international region, first input tier (Alibaba Model Studio
    # pricing page, 2026-10-19). QwenProvider turns thinking off, so these are the
    # non-thinking rates (qwen-plus thinks at $4.00 out).
    'qwen-plus': (0.40, 1.20),
    'qwen-max': (1.60, 6.40),
    'qwen-flash': (0.05, 0.40),
    'qwen3.8-max': (2.00, 6.00),
    'qwen3.8-flash': (0.15, 0.47),
    'llama3.2': (0.0, 0.0),  # local / self-hosted — no per-token cost
}


def _norm(name: str) -> str:
    """One spelling for a model name: no vendor prefix ('anthropic/…'), dots as
    dashes ('claude-3.5-sonnet' → 'claude-3-5-sonnet'), lower case."""
    return (name or '').strip().lower().rsplit('/', 1)[-1].replace('.', '-')


_NORMALISED: dict[str, tuple[float, ...]] = {_norm(k): v for k, v in _PRICES.items()}


def _match(model: str) -> tuple[float, ...] | None:
    m = _norm(model)
    if not m:
        return None
    if m in _NORMALISED:
        return _NORMALISED[m]
    # Longest matching key so 'claude-3-5-sonnet-20241022' → 'claude-3-5-sonnet'.
    best_key = ''
    for key in _NORMALISED:
        if (m.startswith(key) or key in m) and len(key) > len(best_key):
            best_key = key
    return _NORMALISED[best_key] if best_key else None


def estimate_cost(
    model: str, prompt_tokens: int, completion_tokens: int, cached_tokens: int = 0
) -> float:
    """USD estimate for a (model, token-counts) pair. 0.0 for unknown models.

    ``cached_tokens`` is the part of ``prompt_tokens`` the provider served from
    its prompt cache, priced at the model's cache price where it has one.
    """
    price = _match(model)
    if price is None:
        return 0.0
    inp, outp = price[0], price[1]
    cache = price[2] if len(price) > 2 else inp
    prompt = max(0, prompt_tokens or 0)
    cached = min(max(0, cached_tokens or 0), prompt)
    output = max(0, completion_tokens or 0)
    return ((prompt - cached) * inp + cached * cache + output * outp) / 1_000_000


def is_priced(model: str) -> bool:
    """Whether we have a price for this model (vs. estimating 0)."""
    return _match(model) is not None
