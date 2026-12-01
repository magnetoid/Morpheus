"""Settings → AI's usage card counts each Linda turn once, cache priced apart.

A Linda turn is stored twice: her reply carries the tokens, and since v0.88.0
an ``AgentRun`` named ``linda`` carries the same tokens for the dashboards. The
card added both, so every Linda token was counted twice.
"""

from __future__ import annotations

from django.test import TestCase

from core.agents.models import AgentRun
from core.agents.pricing import estimate_cost
from core.assistant.models import AssistantConversation, AssistantMessage
from plugins.installed.admin_dashboard.views_split.settings import _ai_usage_summary


class AiUsageSummaryTests(TestCase):
    def test_a_linda_turn_counts_once_and_its_cache_at_the_cache_price(self):
        conv = AssistantConversation.objects.create(key='user:1:chat:a')
        AssistantMessage.objects.create(
            conversation=conv,
            role='assistant',
            prompt_tokens=89_471,
            completion_tokens=289,
            cached_tokens=85_888,
            model='deepseek-v4-pro',
        )
        AgentRun.objects.create(
            agent_name='linda',
            prompt_tokens=89_471,
            completion_tokens=289,
            cached_tokens=85_888,
            model='deepseek-v4-pro',
        )
        AgentRun.objects.create(
            agent_name='worker', prompt_tokens=1_000, completion_tokens=10, model='gpt-4o-mini'
        )

        usage = _ai_usage_summary(days=30)

        self.assertEqual(usage['total_tokens'], 89_760 + 1_010)
        self.assertEqual(usage['calls'], 2)
        linda = next(r for r in usage['by_model'] if r['model'] == 'deepseek-v4-pro')
        self.assertAlmostEqual(
            linda['cost'], round(estimate_cost('deepseek-v4-pro', 89_471, 289, 85_888), 4)
        )
