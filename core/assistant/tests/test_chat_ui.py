"""Linda's chat page and small window share one script (static/assistant/chat.js).

Both used to carry their own copy of the Markdown renderer and typewriter, so a
fix to one never reached the other. The renderer is run in Node where it is
installed (CI's runner has it); the rest is pinned on the templates.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[1]
CHAT_JS = ROOT / 'static' / 'assistant' / 'chat.js'
ACTIVITY_JS = ROOT / 'static' / 'assistant' / 'activity.js'
TEMPLATES = {
    name: ROOT / 'templates' / 'assistant' / name for name in ('page.html', '_floating_widget.html')
}


def _source(path: Path) -> str:
    return path.read_text(encoding='utf-8')


class SharedScriptTests(SimpleTestCase):
    def test_both_chats_load_the_shared_script_and_keep_no_copy_of_it(self):
        for name, path in TEMPLATES.items():
            source = _source(path)
            self.assertIn("{% static 'assistant/chat.js' %}", source, name)
            self.assertIn("{% static 'assistant/chat.css' %}", source, name)
            for copy in ('function renderMarkdown', 'function makeTypewriter', 'function escapeMd'):
                self.assertNotIn(copy, source, f'{name} still has its own {copy}')

    def test_only_the_shared_script_scrolls_the_chat(self):
        # Every scroll to the bottom yanked a merchant reading higher up back down.
        # chat.js follows the answer only while the reader is at the bottom.
        for path in (*TEMPLATES.values(), ACTIVITY_JS):
            self.assertNotIn('scrollTop = ', _source(path), path.name)
        self.assertIn('scrollTop', _source(CHAT_JS))
        for name, path in TEMPLATES.items():
            self.assertIn('LindaChat.follow(log)', _source(path), name)

    def test_answers_get_a_copy_button(self):
        js = _source(CHAT_JS)
        self.assertIn('navigator.clipboard', js)
        for name, path in TEMPLATES.items():
            self.assertRegex(_source(path), r'(LindaChat|chat\(\))\.decorate\(', name)

    def test_the_answer_copy_leaves_out_the_code_blocks_copy_buttons(self):
        js = _source(CHAT_JS)
        self.assertIn('function answerText(', js)
        self.assertIn('copyButton(function () { return answerText(bodyEl); })', js)
        self.assertNotIn('return bodyEl.innerText', js)

    def test_a_failed_reply_offers_to_send_the_same_message_again(self):
        self.assertIn('Try again', _source(CHAT_JS))
        for name, path in TEMPLATES.items():
            source = _source(path)
            self.assertRegex(source, r'(LindaChat|chat\(\))\.retry\(', name)
            # A click on one of Linda's choices stays marked as an answer when resent,
            # so it can never approve a change (core/assistant/gates.py).
            self.assertIn('reply(text, {answer: isAnswer})', source, name)


class MarkdownTests(SimpleTestCase):
    def setUp(self):
        self.node = shutil.which('node')
        if not self.node:
            if os.environ.get('CI'):
                self.fail('node is missing on CI, so the renderer goes untested')
            self.skipTest('node is not installed here')

    def render(self, text: str) -> str:
        script = (
            f'const c = require({json.dumps(str(CHAT_JS))});'
            f'process.stdout.write(c.renderMarkdown({json.dumps(text)}));'
        )
        done = subprocess.run(
            [self.node, '-e', script], capture_output=True, text=True, timeout=20, check=True
        )
        return done.stdout

    def test_a_table_renders_as_a_table(self):
        html = self.render(
            'Top sellers:\n\n| Product | Sold |\n|---|---:|\n| **Dune** | 12 |\n| Emma | 3 |\n\nDone.'
        )
        self.assertIn('<table>', html)
        self.assertIn('<th>Product</th>', html)
        self.assertIn('<th style="text-align:right">Sold</th>', html)
        self.assertIn('<td><strong>Dune</strong></td>', html)
        self.assertIn('<td style="text-align:right">3</td>', html)
        self.assertNotIn('|', html)
        self.assertIn('<p>Done.</p>', html)

    def test_table_cells_are_escaped(self):
        html = self.render('| a | b |\n|---|---|\n| <script>x</script> | ok |')
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_pipes_inside_a_code_block_stay_code(self):
        html = self.render('```\n| a | b |\n|---|---|\n- not a list\n```')
        self.assertNotIn('<table>', html)
        self.assertNotIn('<li>', html)
        self.assertIn('| a | b |', html)

    def test_a_line_with_pipes_but_no_divider_is_text(self):
        html = self.render('Pick red | blue')
        self.assertNotIn('<table>', html)
        self.assertIn('red | blue', html)

    def test_the_old_formatting_still_works(self):
        html = self.render('**Bold** and `code`\n\n- one\n- two\n\n1. first\n2. second')
        self.assertIn('<strong>Bold</strong>', html)
        self.assertIn('<code>code</code>', html)
        self.assertIn('<ul><li>one</li><li>two</li></ul>', html)
        self.assertIn('<ol><li>first</li><li>second</li></ol>', html)

    def test_text_cannot_forge_a_held_block(self):
        # The renderer marks code blocks and tables with NUL characters; text that
        # carries its own must not pull one of them into a link's address.
        html = self.render(
            '```\n" onclick="alert(1)//\n```\n\n[x](https://example.com/\u00000\u0000)'
        )
        self.assertNotIn('onclick="', html.split('</pre>', 1)[-1])
        self.assertNotIn('\u0000', html)

    def test_only_safe_links(self):
        html = self.render('[ok](/dashboard/) [bad](javascript:alert(1))')
        self.assertIn('<a href="/dashboard/"', html)
        self.assertNotIn('href="javascript', html)
