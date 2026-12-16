"""The options taken over from Janus desktop: answer style, retries, long chats, memory size.

Each one's default is what Linda did before it existed, and each is clamped where it
is read, because a value can reach the row without the form (``settings.set``).
"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.test import TestCase

from core.assistant import janus_engine as eng
from core.assistant import janus_settings
from core.assistant.runtime import Assistant
from plugins.installed.janus.tests.test_janus import _VALID, URL, _set, _stored


class TuningReachesTheEngineTests(TestCase):
    def _config(self, **stored) -> str:
        _set(**stored)
        return eng._config_text('https://s/mcp/')

    def test_the_defaults_are_what_linda_did_before(self):
        text = self._config()
        self.assertIn('api_max_retries: 1\n', text)
        self.assertNotIn('context_length', text)
        self.assertIn('compression:\n  threshold: 0.50\n', text)
        self.assertIn('memory_char_limit: 2200\n', text)
        self.assertIn('user_char_limit: 1375\n', text)
        self.assertNotIn('ANSWER STYLE', Assistant()._system_prompt(context={}))

    def test_each_option_is_written(self):
        text = self._config(
            api_retries=3,
            context_length=128000,
            compress_at_percent=35,
            memory_chars=5000,
            profile_chars=3000,
        )
        self.assertIn('api_max_retries: 3\n', text)
        self.assertIn('  context_length: 128000\n', text)
        self.assertIn('threshold: 0.35\n', text)
        self.assertIn('memory_char_limit: 5000\n', text)
        self.assertIn('user_char_limit: 3000\n', text)

    def test_values_outside_the_limits_are_brought_inside(self):
        text = self._config(
            api_retries=99,
            context_length=8000,
            compress_at_percent=5,
            memory_chars=10,
            profile_chars=10**9,
        )
        self.assertIn('api_max_retries: 3\n', text)
        # Janus refuses to run a model it believes holds less than 64,000 tokens.
        self.assertIn('context_length: 64000\n', text)
        self.assertIn('threshold: 0.30\n', text)
        self.assertIn('memory_char_limit: 2200\n', text)
        self.assertIn('user_char_limit: 5000\n', text)

    def test_the_style_joins_the_prompt_before_the_merchants_instructions(self):
        _set(answer_style='brief', extra_instructions='Always quote prices with VAT.')
        prompt = Assistant()._system_prompt(context={})
        self.assertLess(prompt.index('ANSWER STYLE'), prompt.index('Always quote prices with VAT.'))
        _set(answer_style='pirate')
        self.assertNotIn('ANSWER STYLE', Assistant()._system_prompt(context={}))


class TuningPageTests(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_superuser(
                username='owner', email='owner@example.com', password='x'
            )
        )

    _TUNING = {
        'answer_style': 'formal',
        'api_retries': '2',
        'context_length': '128000',
        'compress_at_percent': '40',
        'fresh_start_tokens': '50000',
        'memory_chars': '4000',
        'profile_chars': '2000',
    }

    def test_a_save_stores_every_option_and_the_page_shows_it(self):
        self.client.post(URL, {**_VALID, **self._TUNING})
        stored = _stored()
        self.assertEqual(stored['answer_style'], 'formal')
        self.assertEqual(
            [stored[k] for k in list(self._TUNING)[1:]],
            [2, 128000, 40, 50000, 4000, 2000],
        )
        body = self.client.get(URL).content.decode()
        for key in self._TUNING:
            self.assertIn(f'id="f-{key}"', body)
        self.assertIn('value="128000"', body)

    def test_a_context_window_janus_would_refuse_is_refused_here(self):
        response = self.client.post(URL, {**_VALID, **self._TUNING, 'context_length': '8000'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'at least 64,000')
        self.assertNotIn('context_length', _stored())

    def test_a_fresh_start_size_below_one_answer_is_refused_and_zero_means_never(self):
        response = self.client.post(URL, {**_VALID, **self._TUNING, 'fresh_start_tokens': '500'})
        self.assertContains(response, 'at least 10,000')
        self.client.post(URL, {**_VALID, **self._TUNING, 'fresh_start_tokens': '0'})
        self.assertEqual(_stored()['fresh_start_tokens'], 0)
        self.assertEqual(janus_settings.fresh_start_tokens(), 0)

    def test_blank_boxes_mean_the_defaults(self):
        blank = {**self._TUNING, 'context_length': '', 'compress_at_percent': ''}
        self.client.post(URL, {**_VALID, **blank})
        self.assertEqual(_stored()['context_length'], 0)
        self.assertEqual(_stored()['compress_at_percent'], 50)


class ModeChipTests(TestCase):
    def test_the_full_page_can_name_the_mode_picked_in_the_small_window(self):
        self.client.force_login(
            get_user_model().objects.create_superuser(
                username='owner', email='owner@example.com', password='x'
            )
        )
        body = self.client.get('/dashboard/assistant/').content.decode()
        self.assertIn('id="linda-mode-chip"', body)
        self.assertIn('"sales": "Sales"', body)
