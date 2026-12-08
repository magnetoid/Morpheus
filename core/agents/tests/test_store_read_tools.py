"""Survey, privacy and review tools answer on an empty store (v0.211.0)."""

from __future__ import annotations

from django.test import TestCase

from core.agents import agent_registry


class ReadToolTests(TestCase):
    def test_they_answer_with_nothing_to_show(self):
        for name in (
            'post_purchase.survey',
            'privacy.requests',
            'privacy.cookie_choices',
            'reviews.list',
            'vendors.applications',
        ):
            tool = agent_registry.get_tool(name)
            self.assertIsNotNone(tool, name)
            self.assertTrue(tool.handler().display, name)
