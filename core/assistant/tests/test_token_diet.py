"""What each of Linda's model calls carries (v0.224.0).

Everything in a call is paid for again by the next one, so these tests hold the
pieces that were cut: the engine's own tools she cannot use yet, the lookups before
an everyday question, and a chat that only ever grows.
"""

from __future__ import annotations

import json
import sqlite3
import time
import types
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from core.assistant import (
    everyday_tools,
    gates,
    janus_contract,
    janus_engine,
    janus_settings,
    prompts,
)
from core.assistant.activity import ProgressReader
from core.assistant.persistence import StoredMessage, get_default_store
from core.assistant.runtime import Assistant

KEY = 'user:1:chat:diet'


class _Home(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(janus_engine, 'linda_janus_home', return_value=Path(tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        self.home = Path(tmp.name) / 'conv' / janus_engine._session_id(KEY)
        self.home.mkdir(parents=True)

    def _sessions(self, *ids, current=''):
        with sqlite3.connect(self.home / 'state.db') as db:
            db.execute('CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY)')
            db.executemany('INSERT INTO sessions VALUES (?)', [(i,) for i in ids])
        janus_engine._save_session_meta(self.home, id=current, turns=1, last_at=time.time())


class SessionSearchTests(_Home):
    """session_search reads earlier sessions; until there is one it finds nothing new."""

    def test_a_new_chat_does_not_carry_it(self):
        self.assertNotIn('session_search', janus_engine.turn_toolsets(KEY))
        self.assertNotIn(
            'session_search', Assistant()._system_prompt(context={}, conversation_key=KEY)
        )

    def test_the_first_session_holds_everything_already(self):
        self._sessions('s1', current='s1')
        self.assertNotIn('session_search', janus_engine.turn_toolsets(KEY))

    def test_it_comes_once_the_chat_has_an_earlier_session(self):
        self._sessions('s1', 's2', current='s2')
        self.assertIn('session_search', janus_engine.turn_toolsets(KEY))
        self.assertIn(
            'session_search', Assistant()._system_prompt(context={}, conversation_key=KEY)
        )

    def test_a_session_about_to_be_replaced_is_an_earlier_one(self):
        self._sessions('s1', current='')
        self.assertIn('session_search', janus_engine.turn_toolsets(KEY))


class FreshStartTests(_Home):
    """A heavy chat starts a new session with the recap, unless she awaits an answer."""

    def _turn(self, tokens=0):
        calls = []

        def janus(argv, **kwargs):
            calls.append(argv)
            if tokens:
                line = {'ev': 'call', 'text': '', 'tokens': tokens, 'cached': 0}
                with (self.home / 'progress.jsonl').open('a', encoding='utf-8') as fh:
                    fh.write(json.dumps(line) + '\n')
            return types.SimpleNamespace(stdout='ok', stderr='session_id: s1', returncode=0)

        with (
            mock.patch.object(janus_engine, 'janus_cmd', return_value=['/opt/janus/bin/janus']),
            mock.patch.object(janus_engine.subprocess, 'run', side_effect=janus),
        ):
            janus_engine.run_janus_turn(
                message='hi', conversation_key=KEY, system_prompt='p', history='Merchant: earlier'
            )
        return calls[0]

    def test_a_light_chat_goes_on(self):
        self._turn(tokens=8_000)
        self.assertIn('--resume', self._turn())

    def test_a_heavy_chat_starts_over_with_the_recap(self):
        self._turn(tokens=janus_settings.DEFAULT_FRESH_START_TOKENS + 1)
        argv = self._turn()
        self.assertNotIn('--resume', argv)
        self.assertIn('Merchant: earlier', argv[argv.index('-q') + 1])

    def test_the_last_call_counts_not_the_sum_of_the_turn(self):
        reader = ProgressReader(self.home / 'p.jsonl')
        (self.home / 'p.jsonl').write_text(
            ''.join(json.dumps({'ev': 'call', 'tokens': t}) + '\n' for t in (20_000, 21_000)),
            encoding='utf-8',
        )
        reader.read()
        self.assertEqual(reader.last_call_tokens, 21_000)

    def test_a_turn_that_never_reached_the_model_leaves_the_size_as_it_was(self):
        self._turn(tokens=8_000)
        self._turn()
        self.assertEqual(janus_engine._session_meta(self.home)['context_tokens'], 8_000)

    def test_a_new_session_does_not_inherit_the_old_ones_size(self):
        self._turn(tokens=900_000)
        self._turn()  # starts over, and says nothing about its own size
        self.assertIn('--resume', self._turn())

    def test_the_merchant_can_switch_it_off(self):
        self._turn(tokens=900_000)
        with mock.patch.object(janus_settings, 'fresh_start_tokens', return_value=0):
            self.assertIn('--resume', self._turn())

    def test_a_chat_waiting_for_a_yes_keeps_its_session(self):
        # The approved call must repeat the refused one's arguments, which only the
        # session holds: the recap carries words.
        self._turn(tokens=900_000)
        store = get_default_store()
        for message in (
            StoredMessage(role='user', content='Set the price to 20'),
            StoredMessage(
                role='tool',
                tool_name='products.update_price',
                tool_output={'error': 'approval_required: ask the merchant'},
            ),
            StoredMessage(role='assistant', content='Shall I?'),
            StoredMessage(role='user', content='yes'),
        ):
            store.append(conversation_key=KEY, message=message)
        self.assertIn('--resume', self._turn())


class AwaitingAnswerTests(TestCase):
    def _chat(self, *messages):
        for message in messages:
            get_default_store().append(conversation_key=KEY, message=message)
        return gates.awaiting_answer(KEY)

    def test_an_ordinary_chat_waits_for_nothing(self):
        self.assertFalse(
            self._chat(
                StoredMessage(role='user', content='orders?'),
                StoredMessage(role='tool', tool_name='orders.search', tool_output={'orders': []}),
                StoredMessage(role='assistant', content='None.'),
                StoredMessage(role='user', content='thanks'),
            )
        )

    def test_a_question_she_asked_is_waiting(self):
        self.assertTrue(
            self._chat(
                StoredMessage(role='user', content='tidy up'),
                StoredMessage(
                    role='tool', tool_name='assistant.ask', tool_output={'question': 'x'}
                ),
                StoredMessage(role='assistant', content='Which?'),
                StoredMessage(role='user', content='the first'),
            )
        )

    def test_an_answered_proposal_is_over_a_message_later(self):
        self.assertFalse(
            self._chat(
                StoredMessage(role='user', content='set it'),
                StoredMessage(
                    role='tool', tool_name='x', tool_output={'error': 'approval_required: ask'}
                ),
                StoredMessage(role='user', content='yes'),
                StoredMessage(role='assistant', content='Done.'),
                StoredMessage(role='user', content='thanks'),
            )
        )

    def test_a_chat_nobody_can_approve_in_never_waits(self):
        # Their prompts are stored like a person's message, but approve nothing: a held
        # change in the last run would keep a scheduled chat growing for good.
        for key in (gates.automation_key(1, 'a1'), gates.external_key('t1', 'c1')):
            for message in (
                StoredMessage(role='user', content='every morning'),
                StoredMessage(
                    role='tool', tool_name='x', tool_output={'error': 'approval_required: ask'}
                ),
                StoredMessage(role='user', content='every morning'),
            ):
                get_default_store().append(conversation_key=key, message=message)
            self.assertFalse(gates.awaiting_answer(key), key)


class EverydayToolsTests(TestCase):
    """The tools most questions need are in the prompt, with their arguments."""

    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            username='o', email='o@example.test', password='x'
        )

    def _prompt(self, key=KEY, **context):
        return Assistant()._system_prompt(
            context={'user': self.user, **context}, conversation_key=key
        )

    def test_every_one_is_a_tool_linda_has(self):
        names = {t.name for t in everyday_tools.offered(user=self.user, mode='general')}
        self.assertEqual(names, set(everyday_tools.NAMES))

    def test_a_line_names_the_tool_as_the_engine_does_with_its_arguments(self):
        prompt = self._prompt()
        line = next(x for x in prompt.splitlines() if 'orders_search(' in x)
        self.assertIn('mcp_morpheus_admin_orders_search(', line)
        for argument in ('status', 'days_back', 'order_number', 'limit'):
            self.assertIn(argument, line)
        self.assertIn('question*', next(x for x in prompt.splitlines() if 'assistant_ask(' in x))

    def test_they_are_left_out_when_every_tool_goes_with_each_call(self):
        with mock.patch.object(janus_settings, 'tool_search_enabled', return_value=False):
            self.assertNotIn('EVERYDAY TOOLS', self._prompt())

    def test_an_external_agent_is_promised_nothing(self):
        # Its token decides what it may reach, and may reach none of these.
        self.assertNotIn('EVERYDAY TOOLS', self._prompt(key=gates.external_key('t1', 'c1')))

    def test_a_mode_shows_only_its_own(self):
        sales = {t.name for t in everyday_tools.offered(user=self.user, mode='sales')}
        self.assertLess(sales, set(everyday_tools.NAMES))

    def test_they_cost_less_than_one_lookup(self):
        block = everyday_tools.prompt(user=self.user, mode='general')
        self.assertLess(len(block), 2400)


class EngineGuidanceTests(SimpleTestCase):
    def test_the_engines_software_building_guidance_is_off(self):
        body = janus_engine._config_text('https://s/mcp/')
        self.assertIn('task_completion_guidance: false', body)
        self.assertIn('agent.task_completion_guidance', janus_contract.CONFIG_KEYS)


class AnswerLanguageTests(SimpleTestCase):
    def test_she_answers_in_the_language_she_was_written_to_in(self):
        """Every other word a turn carries is English, so without a rule of its own a
        Serbian question got an English answer (dotbooks, 2027-01-02)."""
        answers = prompts.LINDA_BASE_PROMPT.split('ANSWERS\n', 1)[1]
        rule = answers.splitlines()[0]
        self.assertIn("language and script of the merchant's latest message", rule)
        self.assertIn('the choices you offer', rule)
