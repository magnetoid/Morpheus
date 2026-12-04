"""Developer material goes only with a Developer-mode message.

The knowledge index held only the platform docs (architecture, the app guide, the
API, release notes), and every message in every mode carried four of their chunks,
a "hi" or a "yes" too: about 1,100 tokens a message, kept in the chat's history and
sent again with every later model call (Montenegro, 2026-12-04).
"""

from __future__ import annotations

import types
from unittest import mock

from django.test import SimpleTestCase

from core.assistant import knowledge
from core.assistant.runtime import Assistant, _format_knowledge

_CHUNKS = [
    {
        'source': 'platform_docs',
        'ref': 'a',
        'title': 'ARCHITECTURE.md',
        'text': 'the hook bus',
        'audience': knowledge.DEVELOPER,
    },
    {'source': 'policies', 'ref': 'p', 'title': 'Returns', 'text': 'within 30 days'},
]


def _retrieved(chunks=_CHUNKS):
    return mock.patch.object(knowledge, 'retrieve', return_value=list(chunks))


class FormatKnowledgeTests(SimpleTestCase):
    def test_a_merchants_message_gets_no_developer_material(self):
        with _retrieved():
            text = _format_knowledge('returns')
        self.assertIn('within 30 days', text)
        self.assertNotIn('the hook bus', text)

    def test_a_developer_mode_message_gets_it(self):
        with _retrieved():
            text = _format_knowledge('returns', developer=True)
        self.assertIn('within 30 days', text)
        self.assertIn('the hook bus', text)

    def test_nothing_left_means_no_block_at_all(self):
        with _retrieved(_CHUNKS[:1]):
            self.assertEqual(_format_knowledge('hi'), '')


class TurnContextTests(SimpleTestCase):
    def _context(self, *, mode, superuser):
        user = types.SimpleNamespace(is_staff=True, is_superuser=superuser, pk=1)
        with (
            _retrieved(),
            mock.patch('core.assistant.runtime._format_recent_memories', return_value=''),
        ):
            return Assistant(store=object())._turn_context(
                message='returns',
                context={'user': user, 'mode': mode},
                conversation_key='user:1:chat:a',
            )

    def test_only_a_superuser_in_developer_mode_gets_developer_material(self):
        self.assertIn('the hook bus', self._context(mode='dev', superuser=True))
        # A staff member asking for Developer mode does not get it (resolve_mode).
        self.assertNotIn('the hook bus', self._context(mode='dev', superuser=False))
        self.assertNotIn('the hook bus', self._context(mode='general', superuser=True))
        self.assertIn('within 30 days', self._context(mode='general', superuser=False))
