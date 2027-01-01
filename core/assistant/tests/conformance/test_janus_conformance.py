"""What Morpheus relies on from Janus, proven against the real Janus.

Everything else in the suite fakes Janus. Here the pinned ``janus`` runs as a
turn runs on a store: wired by the engine's own code (``janus_engine``), with a
stub model on loopback (``stub_model``) and the store's real MCP edge served by
a live test server. Each test drives ``Assistant().stream``, so the turn token,
the gate chain at the edge, the home Janus works in and the run record are the
production ones.

Skipped unless ``JANUS_CONFORMANCE_BIN`` names a Janus executable. With
``JANUS_CONFORMANCE_REPORT`` set, the suite also writes what the model was
offered (tool count and schema size, the baseline for deferred tool schemas).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import LiveServerTestCase, override_settings

from core.agents.models import AgentRun
from core.assistant import janus_contract, janus_engine, janus_home, janus_learning, prompts
from core.assistant.runtime import Assistant
from core.assistant.tests.conformance import stub_model
from plugins.testing import set_app_settings

JANUS = os.environ.get('JANUS_CONFORMANCE_BIN', '')
REPORT = os.environ.get('JANUS_CONFORMANCE_REPORT', '')
LOOPBACK = '127.0.0.1,localhost'
STORE_HOST = 'shop.conformance.test'
# Janus's tool-search bridge (tools/tool_search.py), named in Linda's prompt.
BRIDGE = {'tool_search', 'tool_describe', 'tool_call'}


@unittest.skipUnless(JANUS, 'JANUS_CONFORMANCE_BIN names no Janus to test')
@override_settings(
    SECURE_SSL_REDIRECT=True, SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https')
)
class JanusConformanceTests(LiveServerTestCase):
    # A store's Janus reaches the edge as a turn does in production: loopback by
    # IP and port, naming the store's host and the https scheme in headers
    # (janus_engine._mcp_endpoint). Without them the edge answers 400 for the
    # host or 301 for the scheme, so every store tool listed proves both arrived.
    host = '127.0.0.1'
    report: dict = {}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.model = stub_model.StubModel().start()
        cls.addClassCleanup(cls.model.stop)
        cls.report = {}
        if REPORT:
            cls.addClassCleanup(cls._write_report)

    @classmethod
    def _write_report(cls):
        Path(REPORT).write_text(json.dumps(cls.report, indent=2, sort_keys=True), encoding='utf-8')

    def setUp(self):
        home = tempfile.mkdtemp(prefix='janus-conformance-')
        self.addCleanup(shutil.rmtree, home, True)
        override = self.settings(
            JANUS_BIN=JANUS, LINDA_MCP_URL='', LINDA_JANUS_HOME=home, ALLOWED_HOSTS=[STORE_HOST]
        )
        override.enable()
        self.addCleanup(override.disable)
        # Loopback never goes through a proxy the runner's environment names.
        env = mock.patch.dict(
            os.environ,
            {'NO_PROXY': LOOPBACK, 'no_proxy': LOOPBACK, 'PORT': str(self.server_thread.port)},
        )
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('LINDA_MCP_URL', None)  # put back by env.stop
        set_app_settings(
            self,
            'janus',
            model_source='custom',
            provider='openai',
            model='conformance-model',
            api_key='sk-conformance',
            base_url=self.model.base_url,
            web_search=False,
            turn_timeout_s=120,
            # Every store tool with each call: the scenarios below call store tools
            # by name. The tool-search scenarios switch it on themselves.
            tool_search='off',
        )
        self.user = get_user_model().objects.create_superuser(
            username='conformance', email='conformance@example.test', password='pw'
        )

    # ── helpers ──────────────────────────────────────────────────────────────

    def _key(self, chat: str) -> str:
        return f'user:{self.user.pk}:chat:{chat}'

    def _home(self, chat: str = 'a') -> Path:
        return janus_engine.linda_janus_home() / 'conv' / janus_engine._session_id(self._key(chat))

    def _turn(self, message: str, *answers: stub_model.Answer, chat: str = 'a') -> list[dict]:
        self.model.load(*answers)
        events = list(
            Assistant().stream(
                message=message, conversation_key=self._key(chat), context={'user': self.user}
            )
        )
        self.assertEqual(self.model.unexpected, 0, 'Janus called the model more than scripted')
        return events

    def _result(self, events: list[dict]):
        last = events[-1]
        self.assertIn(last['type'], ('final', 'error'))
        return last['type'], last['result']

    def _tool_results(self, request: dict) -> list[str]:
        return [str(m.get('content') or '') for m in request['messages'] if m.get('role') == 'tool']

    def _session(self, chat: str = 'a') -> dict:
        return json.loads((self._home(chat) / 'janus_session.json').read_text(encoding='utf-8'))

    # ── what the model is offered ────────────────────────────────────────────

    def test_the_model_is_offered_store_tools_and_reviewed_janus_tools_only(self):
        kind, result = self._result(self._turn('How is the shop?', stub_model.text('Fine.')))
        self.assertEqual((kind, result.text), ('final', 'Fine.'))

        first = self.model.requests[0]
        names = {t['function']['name'] for t in first.get('tools') or []}
        store = {n for n in names if n.startswith(stub_model.SERVER_PREFIX)}
        # -t loads these toolsets and nothing else: Janus's default set (terminal,
        # files, code, browser) would reach the web process's environment.
        reviewed = set().union(
            *(janus_contract.TOOLSETS.get(t, set()) for t in janus_engine.turn_toolsets())
        )
        self.assertEqual(names - store - reviewed, set())
        # The edge lists tools only for a valid turn token on the store's host over
        # https, so these prove the token and both headers reached it, and that
        # discovery finished before the first model call.
        self.assertIn(stub_model.store_tool('orders.search'), store)
        self.assertIn(stub_model.store_tool('cms.create_page'), store)

        system = str(first['messages'][0].get('content') or '')
        self.assertIn(janus_engine._SOUL.strip(), system)
        self.assertNotIn('You are Janus', system)
        home = self._home()
        self.assertTrue((home / '.no-bundled-skills').is_file())
        self.assertFalse((home / 'skills' / '.bundled_manifest').exists())

        type(self).report.update(
            {
                'janus': janus_engine.build_of([JANUS]),
                'tools_offered': len(names),
                'store_tools': len(store),
                'janus_tools': sorted(names - store),
                'tool_schema_bytes': len(json.dumps(first.get('tools') or [])),
                'model_paths_probed': sorted(set(self.model.other_paths)),
            }
        )

    # ── a turn through the store ─────────────────────────────────────────────

    def test_a_store_tool_call_goes_through_the_edge_and_back(self):
        events = self._turn(
            'Any orders?',
            stub_model.tool_call('orders.search', {}),
            stub_model.text('No orders yet.'),
        )
        kind, result = self._result(events)
        self.assertEqual((kind, result.text), ('final', 'No orders yet.'))

        # Janus hands the edge's answer back to the model, fenced as data: a
        # product text or a customer note in it is never read as instructions.
        self.assertEqual(len(self.model.requests), 2)
        answer = self._tool_results(self.model.requests[1])[-1]
        fence = f'<untrusted_tool_result source="{stub_model.store_tool("orders.search")}">'
        self.assertTrue(answer.startswith(fence), answer[:200])
        payload = json.loads(answer[answer.index('{') : answer.rindex('}') + 1])
        self.assertEqual(json.loads(payload['result'])['orders'], [])

        # The chat saw the call from the rows the edge records…
        started = [e for e in events if e['type'] == 'tool_call_started']
        finished = [e for e in events if e['type'] == 'tool_call_finished']
        self.assertEqual([e['name'] for e in started], ['orders.search'])
        self.assertEqual([e['name'] for e in finished], ['orders.search'])
        # …and the step from the progress hooks Janus ran.
        steps = [e for e in events if e['type'] == 'step']
        self.assertEqual([s['state'] for s in steps], ['running', 'done'])
        self.assertIsInstance(steps[-1]['ms'], int)

        # Usage comes from state.db: two calls of 100 in / 10 out.
        run = AgentRun.objects.get()
        self.assertEqual(run.state, 'completed')
        self.assertEqual((run.prompt_tokens, run.completion_tokens), (200, 20))
        self.assertEqual(run.tool_call_count, 1)
        self.assertEqual(run.metadata['api_calls'], 2)
        self.assertEqual(run.metadata['janus_commit'], janus_engine.build_of([JANUS])['commit'])

    def test_a_write_is_refused_until_the_merchant_says_yes(self):
        from plugins.installed.cms.models import Page

        events = self._turn(
            'Make an About page.',
            stub_model.tool_call('cms.create_page', {'title': 'About', 'body': '<p>Hi</p>'}),
            stub_model.text('Shall I create it?'),
        )
        self.assertEqual(self._result(events)[0], 'final')
        (answer,) = self._tool_results(self.model.requests[1])
        self.assertIn('approval_required', answer)
        self.assertFalse(Page.objects.filter(title='About').exists())

    # ── tool search on (Settings → AI → Janus) ───────────────────────────────

    def _bridged(self, dotted: str, args: dict) -> stub_model.Answer:
        return stub_model.tool_call(
            'tool_call', {'name': stub_model.store_tool(dotted), 'arguments': args}
        )

    def test_with_tool_search_on_only_the_bridge_goes_with_each_call(self):
        set_app_settings(self, 'janus', tool_search='on')
        kind, _ = self._result(self._turn('How is the shop?', stub_model.text('Fine.')))
        self.assertEqual(kind, 'final')

        first = self.model.requests[0]
        names = {t['function']['name'] for t in first.get('tools') or []}
        self.assertEqual({n for n in names if n.startswith(stub_model.SERVER_PREFIX)}, set())
        self.assertLessEqual(BRIDGE, names)
        reviewed = set().union(
            *(janus_contract.TOOLSETS.get(t, set()) for t in janus_engine.turn_toolsets())
        )
        self.assertEqual(names - reviewed - BRIDGE, set())
        # Her prompt says how to find a tool instead of "your tools are listed".
        system = str(first['messages'][0].get('content') or '')
        self.assertIn(prompts.TOOLS_ON_REQUEST, system)
        self.assertNotIn(prompts.TOOLS_LISTED, system)
        type(self).report['tool_search_on'] = {
            'tools_offered': len(names),
            'tool_schema_bytes': len(json.dumps(first.get('tools') or [])),
        }

    def test_what_every_call_carries_stays_small(self):
        """Each model call resends the prompt and the tool descriptions, so a greeting
        shows what every step of every chat costs. It was 27,500 characters on Grok
        (v0.256) and 12,300 after the diet; a raise here needs a reason."""
        set_app_settings(self, 'janus', tool_search='on', model='grok-4.6')
        kind, _ = self._result(self._turn('Hi', stub_model.text('Hello.')))
        self.assertEqual(kind, 'final')
        request = self.model.requests[0]
        self.assertLess(len(json.dumps(request, ensure_ascii=False)), 14_000)

        # What Janus tells its own users, and its coding agents, is not for Linda.
        system = str(request['messages'][0].get('content') or '')
        for text in ('CLI AI Agent', 'Active Janus profile', 'janus-agent', 'home directory'):
            self.assertNotIn(text, system)
        names = {t['function']['name'] for t in request['tools']}
        self.assertEqual(names & set(janus_home.DEFERRED_TOOLS), set())

    def test_a_janus_tool_kept_behind_the_search_is_still_found(self):
        set_app_settings(self, 'janus', tool_search='on')
        self._turn(
            'Remember how we do this.',
            stub_model.tool_call('tool_search', {'query': 'skill_manage create skill'}),
            stub_model.text('Found it.'),
        )
        self.assertIn('skill_manage', self._tool_results(self.model.requests[1])[-1])

    def test_with_tool_search_on_a_store_tool_still_goes_through_the_edge(self):
        set_app_settings(self, 'janus', tool_search='on')
        events = self._turn(
            'Any orders?',
            stub_model.tool_call('tool_search', {'query': 'search orders'}),
            self._bridged('orders.search', {}),
            stub_model.text('No orders yet.'),
        )
        kind, result = self._result(events)
        self.assertEqual((kind, result.text), ('final', 'No orders yet.'))

        found = self._tool_results(self.model.requests[1])[-1]
        self.assertIn(stub_model.store_tool('orders.search'), found)
        # A match says what the tool takes, so she runs it without a second lookup.
        self.assertIn('arguments', found)
        self.assertIn('order_number', found)
        answer = self._tool_results(self.model.requests[2])[-1]
        payload = json.loads(answer[answer.index('{') : answer.rindex('}') + 1])
        self.assertEqual(json.loads(payload['result'])['orders'], [])

        # The edge recorded the store tool under its own name, and the hooks
        # reported it so: the lookup is a finished step, the call a full one.
        started = [e['name'] for e in events if e['type'] == 'tool_call_started']
        self.assertEqual(started, ['orders.search'])
        steps = [e for e in events if e['type'] == 'step']
        self.assertEqual(
            [(s['tool'], s['state']) for s in steps],
            [
                ('tool_search', 'done'),
                (stub_model.store_tool('orders.search'), 'running'),
                (stub_model.store_tool('orders.search'), 'done'),
            ],
        )
        self.assertEqual(steps[-1]['store_tool'], 'orders.search')

    def test_an_everyday_tool_runs_without_a_lookup(self):
        """Its name and arguments are in the prompt, so the bridge takes the call at once."""
        set_app_settings(self, 'janus', tool_search='on')
        events = self._turn(
            'Any orders?', self._bridged('orders.search', {}), stub_model.text('No orders yet.')
        )
        self.assertEqual(self._result(events)[0], 'final')
        first = self.model.requests[0]
        system = str(first['messages'][0].get('content') or '')
        self.assertIn(f'{stub_model.store_tool("orders.search")}(', system)
        answer = self._tool_results(self.model.requests[1])[-1]
        payload = json.loads(answer[answer.index('{') : answer.rindex('}') + 1])
        self.assertEqual(json.loads(payload['result'])['orders'], [])

    def test_a_heavy_chat_starts_over_and_can_search_what_it_left(self):
        set_app_settings(self, 'janus', tool_search='on')
        self._turn('First.', stub_model.text('One.'))
        names = {t['function']['name'] for t in self.model.requests[0]['tools']}
        self.assertNotIn('session_search', names)
        old = self._session()
        # What the last call read (stub_model's 110 tokens) came from the progress hook.
        self.assertEqual(
            old['context_tokens'], stub_model.PROMPT_TOKENS + stub_model.COMPLETION_TOKENS
        )

        with mock.patch.object(janus_engine.janus_settings, 'fresh_start_tokens', return_value=50):
            self._turn('Second.', stub_model.text('Two.'))
        self.assertNotEqual(self._session()['id'], old['id'])
        request = self.model.requests[0]
        self.assertIn('One.', str(request['messages'][-1]['content']))  # the recap
        self.assertEqual(len(request['messages']), 2)
        self.assertIn('session_search', {t['function']['name'] for t in request['tools']})

    def test_with_tool_search_on_a_write_still_needs_the_merchants_yes(self):
        from plugins.installed.cms.models import Page

        set_app_settings(self, 'janus', tool_search='on')
        events = self._turn(
            'Make an About page.',
            self._bridged('cms.create_page', {'title': 'About', 'body': '<p>Hi</p>'}),
            stub_model.text('Shall I create it?'),
        )
        self.assertEqual(self._result(events)[0], 'final')
        (answer,) = self._tool_results(self.model.requests[1])
        self.assertIn('approval_required', answer)
        self.assertFalse(Page.objects.filter(title='About').exists())

    # ── sessions ─────────────────────────────────────────────────────────────

    def test_a_conversation_resumes_and_a_lost_session_starts_fresh(self):
        started = time.time()
        self._turn('First.', stub_model.text('One.'))
        first = self._session()
        self.assertEqual(first['turns'], 1)
        # A timed-out turn's tokens are found through this lookup.
        self.assertEqual(janus_engine._session_started_since(self._home(), started), first['id'])

        self._turn('Second.', stub_model.text('Two.'))
        second = self._session()
        self.assertEqual((second['id'], second['turns']), (first['id'], 2))
        transcript = [m.get('content') for m in self.model.requests[0]['messages']]
        self.assertIn('One.', transcript)

        lost = {**self._session(), 'id': '20200101_000000_gone00'}
        (self._home() / 'janus_session.json').write_text(json.dumps(lost), encoding='utf-8')
        kind, result = self._result(self._turn('Third.', stub_model.text('Three.')))
        self.assertEqual((kind, result.text), ('final', 'Three.'))
        self.assertNotIn(self._session()['id'], (first['id'], lost['id']))

    # ── failures ─────────────────────────────────────────────────────────────

    def test_an_empty_reply_is_a_failed_turn(self):
        # Janus retries an empty reply three times before giving up.
        events = self._turn('Hello?', *[stub_model.empty() for _ in range(4)])
        self.assertEqual(len(self.model.requests), 4)
        kind, result = self._result(events)
        self.assertEqual(kind, 'error')
        self.assertNotIn('No reply', result.text)
        self.assertEqual(AgentRun.objects.get().state, 'failed')

    def test_a_model_error_is_a_failed_turn(self):
        events = self._turn('Hello?', stub_model.error(500))
        self.assertEqual(self._result(events)[0], 'error')
        self.assertEqual(AgentRun.objects.get().state, 'failed')
        # The status reaches the chat from the api_request_error hook; the
        # provider's text never does (it can quote a key).
        retries = [e for e in events if e['type'] == 'retry']
        self.assertEqual([e['status'] for e in retries], [500])

    def test_the_retry_setting_asks_the_model_again(self):
        set_app_settings(self, 'janus', api_retries=2)
        events = self._turn('Hello?', stub_model.error(500), stub_model.text('Back again.'))
        kind, result = self._result(events)
        self.assertEqual((kind, result.text), ('final', 'Back again.'))
        self.assertEqual(len(self.model.requests), 2)

    def test_a_provider_without_credit_hands_over_to_the_next(self):
        # Both providers are the same stub; the model name tells them apart.
        set_app_settings(
            self,
            'ai_assistant',
            deepseek_api_key='conformance-backup',
            deepseek_base_url=self.model.base_url,
            deepseek_model='deepseek-chat',
        )
        events = self._turn('Hello?', stub_model.error(402), stub_model.text('From the backup.'))
        kind, result = self._result(events)
        self.assertEqual((kind, result.text), ('final', 'From the backup.'))
        self.assertEqual(
            [r['model'] for r in self.model.requests], ['conformance-model', 'deepseek-chat']
        )
        switched = [e for e in events if e['type'] == 'provider_switch']
        self.assertEqual([e['to'] for e in switched], ['DeepSeek'])
        self.assertEqual(AgentRun.objects.get().model, 'deepseek-chat')

    # ── what Janus learns ────────────────────────────────────────────────────

    def test_notes_survive_the_turn_and_the_next_one_can_add_to_them(self):
        for note in ('The shop ships on Fridays.', 'Returns take 30 days.'):
            self._turn(
                'Remember this.',
                stub_model.tool_call(
                    'memory', {'action': 'add', 'target': 'memory', 'content': note}
                ),
                stub_model.text('Noted.'),
            )
            # The last tool result is this turn's: a resumed session carries the last.
            answer = self._tool_results(self.model.requests[1])[-1]
            # A hydrated MEMORY.md that did not round-trip reads to Janus as edited
            # by someone else, and it refuses every later write.
            self.assertNotIn('error', json.loads(answer))
        texts = [n['text'] for n in janus_learning.notes()['store']]
        self.assertEqual(texts, ['The shop ships on Fridays.', 'Returns take 30 days.'])

    def test_a_larger_memory_setting_holds_notes_the_default_refuses(self):
        # Two notes of 1,500 characters: over Janus's 2,200, inside the setting's 5,000.
        set_app_settings(
            self,
            'janus',
            memory_chars=5000,
            profile_chars=2000,
            context_length=128000,
            compress_at_percent=40,
        )
        for word in ('alpha ', 'omega '):
            self._turn(
                'Remember this.',
                stub_model.tool_call(
                    'memory', {'action': 'add', 'target': 'memory', 'content': word * 250}
                ),
                stub_model.text('Noted.'),
            )
            answer = self._tool_results(self.model.requests[1])[-1]
            self.assertNotIn('error', json.loads(answer))
        self.assertEqual(len(janus_learning.notes()['store']), 2)
