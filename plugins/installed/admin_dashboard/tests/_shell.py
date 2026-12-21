"""The dashboard shell as one text, for tests that read its styles and scripts.

base.html loads its own styles and scripts from static files (v0.231.1), so the
browser caches them instead of downloading ~80 KB with every page. A test that
checks a rule or a script of the shell reads this: base.html with each of those
files put back where it is loaded, inside the tag it would have had.
"""

from __future__ import annotations

import re
from pathlib import Path

_APP = Path(__file__).resolve().parents[1]
_STATIC = _APP / 'static/admin_dashboard'

#: The files base.html loads in place of what used to be written into it.
SHELL_ASSETS = ('shell-icons.js', 'shell-tokens.css', 'shell.css', 'shell-body.js')


def shell_source() -> str:
    text = (_APP / 'templates/admin_dashboard/base.html').read_text(encoding='utf-8')
    for name in SHELL_ASSETS:
        body = (_STATIC / name).read_text(encoding='utf-8')
        tag = 'style' if name.endswith('.css') else 'script'
        pattern = re.compile(
            r'<(?:link rel="stylesheet" href|script src)="\{% static \'admin_dashboard/'
            + re.escape(name)
            + r"' %\}\">(?:</script>)?"
        )
        assert len(pattern.findall(text)) == 1, f'base.html must load {name} once'
        text = pattern.sub(lambda _m, b=body, t=tag: f'<{t}>\n{b}</{t}>', text)
    return text
