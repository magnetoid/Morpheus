"""One provider after another until one answers.

On dotbooks (2027-01-01) the store's provider had no credit, the next one could not
start (Janus's image lacked its package), five others had keys, and Linda answered
nothing: a backup was used only when the merchant had ticked it.

No test here starts Janus: ``subprocess.run`` is faked.
"""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

import core.assistant.janus_engine as eng
from core.agents.provider_registry import ProviderConfig
from core.assistant import activity, janus_providers, janus_sessions, runtime

MODELS = {
    'openai': 'gpt-4o-mini',
    'anthropic': 'claude-haiku-5-5',
    'deepseek': 'deepseek-v4-pro',
    'openrouter': 'some/unpriced-model',
}


class _Proc:
    def __init__(self, stdout='', stderr='', returncode=0):
        self.stdout, self.stderr, self.returncode = stdout, stderr, returncode


class _Chain(TestCase):
    """A store on Anthropic that also holds keys for DeepSeek, OpenAI and OpenRouter."""

    active = 'anthropic'

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.keys = {name: f'key-{name}' for name in MODELS}
        self.ticked: list[str] = []
        self.auto = True
        registry = 'core.agents.provider_registry'
        settings = janus_providers.janus_settings
        for patcher in (
            mock.patch(f'{registry}.get_active_provider_name', side_effect=lambda: self.active),
            mock.patch(f'{registry}.get_provider_config', side_effect=self._conf),
            mock.patch.object(settings, 'custom_provider', return_value=None),
            mock.patch.object(settings, 'fallback_providers', side_effect=lambda: self.ticked),
            mock.patch.object(settings, 'auto_fallback', side_effect=lambda: self.auto),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        alert = mock.patch('core.staff_alerts.tell_staff')
        self.told = alert.start()
        self.addCleanup(alert.stop)

    def _conf(self, name):
        return ProviderConfig(
            provider=name,
            api_key=self.keys.get(name, ''),
            base_url='',
            model=MODELS.get(name, ''),
            embedding_model='',
        )

    def _names(self, choice=''):
        return [link.name for link in janus_providers.provider_chain(choice)]


class ChainOrderTests(_Chain):
    def test_every_provider_with_a_key_stands_behind_the_chosen_one(self):
        self.assertEqual(self._names(), ['anthropic', 'openai', 'deepseek', 'openrouter'])

    def test_the_ticked_ones_come_first(self):
        self.ticked = ['deepseek']
        self.assertEqual(self._names()[:3], ['anthropic', 'deepseek', 'openai'])

    def test_the_switch_leaves_only_the_ticked_ones(self):
        self.auto, self.ticked = False, ['deepseek']
        self.assertEqual(self._names(), ['anthropic', 'deepseek'])

    def test_a_provider_without_a_key_is_passed_over(self):
        self.keys['anthropic'] = ''
        self.assertEqual(self._names(), ['openai', 'deepseek', 'openrouter'])

    def test_a_provider_janus_cannot_run_is_passed_over(self):
        self.active = 'packy'
        self.assertEqual(self._names()[0], 'openai')

    def test_with_nothing_to_stand_in_it_is_refused(self):
        self.active, self.keys = 'packy', {'packy': 'k'}
        with self.assertRaises(eng.UnsupportedProvider):
            self._names()

    def test_an_unpriced_model_is_no_backup_under_a_spend_cap(self):
        with mock.patch('core.agents.guardrails.daily_spend_cap_usd', return_value=5.0):
            self.assertNotIn('openrouter', self._names())

    def test_a_provider_that_failed_is_asked_last_until_its_key_changes(self):
        first = janus_providers.provider_chain()[0]
        janus_providers.rest(first, 402)
        self.assertEqual(self._names()[-1], 'anthropic')
        self.assertEqual(self._names('anthropic')[0], 'anthropic')  # picked by hand
        self.keys['anthropic'] = 'a-new-key'
        self.assertEqual(self._names()[0], 'anthropic')

    def test_staff_hear_of_it_once_and_never_see_the_key(self):
        first = janus_providers.provider_chain()[0]
        janus_providers.rest(first, 402)
        janus_providers.rest(first, 402)
        self.told.assert_called_once()
        self.assertIn('no credit left', str(self.told.call_args))
        self.assertNotIn(first.api_key, str(self.told.call_args))

    def test_an_outage_is_not_held_against_a_provider(self):
        janus_providers.rest(janus_providers.provider_chain()[0], 503)
        self.assertEqual(self._names()[0], 'anthropic')
        self.told.assert_not_called()


class ChainTurnTests(_Chain):
    def setUp(self):
        super().setUp()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for patcher in (
            mock.patch.object(eng, 'janus_cmd', return_value=['/opt/janus/bin/janus']),
            mock.patch.object(eng, 'linda_janus_home', return_value=Path(tmp.name)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.asked: list[str] = []
        self.configs: list[str] = []

    def _turn(self, answers):
        """``answers``: provider → (process result, lines the hook wrote)."""

        def run(argv, **kwargs):
            name = argv[argv.index('--provider') + 1]
            home = Path(kwargs['env']['JANUS_HOME'])
            self.asked.append(name)
            self.configs.append((home / 'config.yaml').read_text())
            proc, lines = answers[name]
            with (home / activity.PROGRESS_FILE).open('a') as fh:
                fh.writelines(json.dumps(line) + '\n' for line in lines)
            return proc

        with mock.patch.object(eng.subprocess, 'run', side_effect=run):
            return eng.run_janus_turn(message='hi', conversation_key='c', system_prompt='p')

    NO_PACKAGE = _Proc(
        "Failed to initialize agent: The 'anthropic' package is required", returncode=1
    )

    @staticmethod
    def _call(provider, model):
        return {'ev': 'call', 'provider': provider, 'model': model, 'tokens': 10}

    def test_one_that_cannot_start_hands_the_message_to_the_next(self):
        out = self._turn(
            {
                'anthropic': (self.NO_PACKAGE, []),
                'openai-api': (
                    _Proc('Hello', 'session_id: s1'),
                    [self._call('openai-api', 'gpt-4o-mini')],
                ),
            }
        )
        self.assertEqual(self.asked, ['anthropic', 'openai-api'])
        self.assertEqual(out['text'], 'Hello')
        self.assertEqual(out['switched']['from'], 'Anthropic')
        self.assertEqual(out['switched']['to'], 'OpenAI')
        # The one that failed is not offered to Janus as a backup again.
        self.assertNotIn('provider: "anthropic"', self.configs[1])
        self.assertEqual(self._names()[-1], 'anthropic')

    def test_janus_moving_to_a_backup_itself_is_named_and_priced_as_the_backup(self):
        lines = [
            {'ev': 'retry', 'status': 402, 'provider': 'anthropic', 'model': 'claude-haiku-5-5'},
            self._call('deepseek', 'deepseek-v4-pro'),
        ]
        usage = {'input_tokens': 5, 'output_tokens': 1, 'model': 'claude-haiku-5-5'}
        with mock.patch.object(eng, '_bill', return_value=usage):
            out = self._turn({'anthropic': (_Proc('Hello', 'session_id: s1'), lines)})
        self.assertEqual(self.asked, ['anthropic'])
        self.assertEqual(out['provider'], 'deepseek')
        self.assertEqual(out['usage']['model'], 'deepseek-v4-pro')
        self.assertEqual(out['switched']['why'], 'the account has no credit left')
        self.assertEqual(self._names()[-1], 'anthropic')

    def test_a_turn_that_reached_a_model_is_never_run_twice(self):
        # It may have changed the store already.
        out = self._turn(
            {'anthropic': (self.NO_PACKAGE, [self._call('anthropic', 'claude-haiku-5-5')])}
        )
        self.assertEqual(self.asked, ['anthropic'])
        self.assertTrue(out['error'])

    def test_the_backups_keys_travel_with_the_turn(self):
        links = janus_providers.provider_chain()
        entries, env = eng._fallback_wiring(links[1:])
        self.assertEqual([e['provider'] for e in entries], ['openai-api', 'deepseek', 'openrouter'])
        self.assertEqual(env['DEEPSEEK_API_KEY'], 'key-deepseek')
        self.assertEqual(env['OPENROUTER_API_KEY'], 'key-openrouter')


class ContextOnceTests(SimpleTestCase):
    """What a session was told once is not sent to it again."""

    FACTS = (
        'The merchant opened Linda from: Orders /dashboard/orders/\n\n'
        'What you know about this store:\n  • Ships on Fridays\n  • Prices include VAT'
    )

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        janus_sessions._save_session_meta(self.home, id='s1', turns=1)
        janus_sessions._remember_context(self.home, self.FACTS)

    def _sent(self, context, session='s1'):
        return janus_sessions._context_to_send(self.home, context, session)

    def test_the_same_facts_are_left_out(self):
        self.assertEqual(self._sent(self.FACTS), '')

    def test_a_new_fact_comes_with_its_heading_only(self):
        sent = self._sent(self.FACTS + '\n  • Closed on Mondays')
        self.assertEqual(sent, 'What you know about this store:\n  • Closed on Mondays')

    def test_another_page_is_told(self):
        moved = self.FACTS.replace('Orders /dashboard/orders/', 'Stock /dashboard/stock/')
        self.assertEqual(
            self._sent(moved), 'The merchant opened Linda from: Stock /dashboard/stock/'
        )

    def test_a_page_she_came_back_to_is_told_again(self):
        moved = self.FACTS.replace('Orders /dashboard/orders/', 'Stock /dashboard/stock/')
        janus_sessions._remember_context(self.home, moved)
        self.assertIn('Orders /dashboard/orders/', self._sent(self.FACTS))

    def test_a_changed_fact_is_told_again(self):
        facts = 'What you know:\n  • [store] free_shipping: over 50'
        janus_sessions._remember_context(self.home, facts)
        self.assertEqual(self._sent(facts), '')
        janus_sessions._remember_context(self.home, facts.replace('50', '60'))
        self.assertEqual(self._sent(facts), facts)

    def test_pieces_of_one_document_are_each_told_once(self):
        # They carry the same title, and share nothing else.
        pieces = 'KNOWLEDGE:\n  • Returns: thirty days\n  • Returns: free above 50'
        janus_sessions._remember_context(self.home, pieces)
        self.assertEqual(self._sent(pieces), '')

    def test_what_did_not_fit_is_not_noted_as_told(self):
        facts = 'What you know:\n' + '\n'.join(
            f'  • [store] fact_{i}: ' + str(i) * 4_900 for i in range(10)
        )
        first = self._sent(facts, 's2')
        self.assertLessEqual(len(first), janus_sessions.CONTEXT_LIMIT)
        self.assertEqual(first.count('  • '), 4)
        self.assertTrue(first.endswith('3' * 4_900))  # whole, never cut
        janus_sessions._save_session_meta(self.home, id='s2')
        janus_sessions._remember_context(self.home, first)
        second = self._sent(facts, 's2')
        self.assertIn('fact_4:', second)
        self.assertNotIn('fact_3:', second)

    def test_another_session_is_told_everything(self):
        self.assertEqual(self._sent(self.FACTS, 's2'), self.FACTS)
        self.assertEqual(self._sent(self.FACTS, ''), self.FACTS)


class RecapTests(SimpleTestCase):
    def test_older_messages_are_shortened_and_the_last_ones_kept(self):
        from core.assistant.persistence import StoredMessage

        history = [StoredMessage(role='user', content=f'{i} ' + 'x' * 1500) for i in range(8)]
        lines = runtime._format_janus_history(history).split('\n')
        sizes = [len(line) for line in lines if line.startswith('Merchant')]
        self.assertEqual(len(sizes), 8)
        self.assertTrue(all(size < 330 for size in sizes[:4]), sizes)
        self.assertTrue(all(size > 1500 for size in sizes[4:]), sizes)
