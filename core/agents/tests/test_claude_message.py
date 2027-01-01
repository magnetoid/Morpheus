"""The one Messages call both provider stacks make.

The SDK's 1.x has no ``temperature`` argument and no ``**kwargs``, so until v0.255.0
every Claude call of both stacks raised a TypeError before it left the process; the
tests passed because they called a mock.
"""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from unittest import mock

import anthropic
from django.test import SimpleTestCase

from core.agents.llm import claude_message
from core.agents.pricing import _match, is_priced


class ClaudeMessageTests(SimpleTestCase):
    def _sent(self, model, **kwargs):
        client = anthropic.Anthropic(api_key='not-a-key')
        real = inspect.signature(client.messages.create)
        create = mock.Mock()
        fake = SimpleNamespace(messages=SimpleNamespace(create=create))
        claude_message(
            fake,
            model=model,
            messages=[{'role': 'user', 'content': 'hi'}],
            max_tokens=300,
            **kwargs,
        )
        sent = create.call_args.kwargs
        real.bind(**sent)  # the installed SDK takes every argument
        return sent

    def test_no_sampling_argument_is_ever_sent(self):
        for model in ('claude-haiku-5-5', 'claude-opus-4-8', 'claude-haiku-4-5'):
            self.assertNotIn('temperature', self._sent(model, system='s'))

    def test_claude_5_gets_room_to_think_on_top_of_the_answer(self):
        sent = self._sent('claude-sonnet-5-6')
        self.assertEqual(sent['output_config'], {'effort': 'low'})
        self.assertGreater(sent['max_tokens'], 300)

    def test_an_older_model_is_sent_what_the_caller_asked_for(self):
        for model in ('claude-haiku-4-5', 'claude-opus-4-20250514', 'claude-3-7-sonnet-latest'):
            sent = self._sent(model)
            self.assertEqual(sent['max_tokens'], 300, model)
            self.assertNotIn('output_config', sent, model)


class ClaudePriceTests(SimpleTestCase):
    def test_every_current_model_has_its_own_price(self):
        expected = {
            'claude-opus-5-6': (4.0, 20.0),
            'claude-sonnet-5-6': (2.0, 10.0),
            'claude-haiku-5-5': (0.1, 0.5),
            'claude-fable-5-2': (8.0, 40.0),
            'claude-opus-4-7': (5.0, 25.0),
            'anthropic/claude-sonnet-5.6': (2.0, 10.0),
        }
        for model, price in expected.items():
            self.assertTrue(is_priced(model), model)
            self.assertEqual(_match(model)[:2], price, model)
