"""Token → USD cost estimation (`core/agents/pricing.py`)."""

from __future__ import annotations

from django.test import SimpleTestCase

from core.agents.pricing import estimate_cost, is_priced


class PricingTests(SimpleTestCase):
    def test_known_model_cost(self):
        # gpt-4o-mini: $0.15/1M in, $0.60/1M out.
        cost = estimate_cost('gpt-4o-mini', 1_000_000, 1_000_000)
        self.assertAlmostEqual(cost, 0.75, places=4)

    def test_dated_suffix_matches_base_price(self):
        a = estimate_cost('claude-3-5-sonnet-20241022', 1_000_000, 0)
        b = estimate_cost('claude-3-5-sonnet', 1_000_000, 0)
        self.assertEqual(a, b)
        self.assertAlmostEqual(a, 3.0, places=4)

    def test_unknown_model_is_zero(self):
        self.assertEqual(estimate_cost('mystery-model-9000', 1000, 1000), 0.0)
        self.assertFalse(is_priced('mystery-model-9000'))

    def test_local_model_is_free(self):
        self.assertTrue(is_priced('llama3.2'))
        self.assertEqual(estimate_cost('llama3.2', 5_000_000, 5_000_000), 0.0)

    def test_negative_tokens_floored(self):
        self.assertEqual(estimate_cost('gpt-4o-mini', -10, -10), 0.0)

    def test_cached_prompt_tokens_cost_the_cache_price(self):
        # dotbooks, 2026-12-01: two messages, 131,649 prompt tokens of which
        # 85,888 came from DeepSeek's cache, 701 output. DeepSeek's peak price:
        # $1.32 fresh, $0.044 cached, $3.96 out per million.
        cost = estimate_cost('deepseek-v4-pro', 131_649, 701, 85_888)
        expected = (45_761 * 1.32 + 85_888 * 0.044 + 701 * 3.96) / 1_000_000
        self.assertAlmostEqual(cost, expected, places=9)
        self.assertAlmostEqual(cost, 0.0670, places=4)

    def test_grok_is_priced_as_its_own_version(self):
        # It matched 'grok-4': five grok-4.6 replies, mostly from the cache, showed five
        # times what xAI charges.
        cost = estimate_cost('xai/grok-4.6', 251_138, 4_093, 200_000)
        self.assertAlmostEqual(cost, (51_138 * 2 + 200_000 * 0.5 + 4_093 * 6) / 1_000_000)

    def test_every_claude_model_since_4_5_has_a_cache_price(self):
        for model in (
            'claude-haiku-4-5',
            'claude-opus-4-5',
            'claude-opus-4-8',
            'claude-opus-5',
            'claude-sonnet-5',
            'claude-haiku-5-5',
            'claude-fable-5',
            'claude-fable-5-1',
        ):
            fresh = estimate_cost(model, 1_000_000, 0)
            self.assertLessEqual(estimate_cost(model, 1_000_000, 0, 1_000_000), fresh / 9, model)

    def test_a_model_without_a_cache_price_prices_cached_tokens_as_input(self):
        self.assertEqual(
            estimate_cost('gpt-4o-mini', 1_000_000, 0, 600_000),
            estimate_cost('gpt-4o-mini', 1_000_000, 0),
        )

    def test_cached_tokens_never_exceed_the_prompt(self):
        self.assertEqual(
            estimate_cost('deepseek-v4-pro', 1_000, 0, 5_000),
            estimate_cost('deepseek-v4-pro', 1_000, 0, 1_000),
        )
        self.assertEqual(
            estimate_cost('deepseek-v4-pro', 1_000, 0, -5),
            estimate_cost('deepseek-v4-pro', 1_000, 0),
        )

    def test_every_default_provider_model_is_priced(self):
        # An unpriced default drops the provider from Linda's model picker and
        # from the backup list without a word (janus_engine filters on
        # is_priced), and the spend cap sees $0 for every turn it serves.
        from core.agents.provider_registry import _DEFAULT_MODELS

        for provider, model in _DEFAULT_MODELS.items():
            with self.subTest(provider=provider, model=model):
                self.assertTrue(is_priced(model))

    def test_vendor_prefix_and_dots_match_the_dashed_key(self):
        # OpenRouter names models 'vendor/name' and writes versions with dots.
        self.assertEqual(
            estimate_cost('anthropic/claude-3.5-sonnet', 1_000_000, 0),
            estimate_cost('claude-3-5-sonnet', 1_000_000, 0),
        )
        self.assertTrue(is_priced('openai/gpt-4.1-mini'))
        self.assertTrue(is_priced('gpt-4.1-mini'))
