"""Shared HTML sanitiser for staff/AI-authored rich text rendered with ``|safe``.

Any model field whose value reaches a template through ``|safe`` (product
descriptions, CMS bodies, section rich-text) MUST be sanitised on save — a
compromised staff session, a GraphQL/agent write, or prompt-injected LLM output
would otherwise persist stored XSS. This is the single allowlist; ``cms`` keeps
its own richer allowlist (iframes/tables) for long-form editorial pages.
"""

from __future__ import annotations

from html.parser import HTMLParser

import bleach

# Deliberately narrower than the CMS allowlist: product copy is short rich text,
# not embeds. No iframe/script/style; links are http/https/mailto only.
_ALLOWED_TAGS = [
    'p',
    'br',
    'strong',
    'b',
    'em',
    'i',
    'u',
    's',
    'a',
    'ul',
    'ol',
    'li',
    'blockquote',
    'code',
    'pre',
    'h2',
    'h3',
    'h4',
    'span',
    'hr',
]
_ALLOWED_ATTRS = {
    '*': ['class'],
    'a': ['href', 'title', 'target', 'rel'],
}
_ALLOWED_PROTOCOLS = ['http', 'https', 'mailto']


def sanitize_richtext(html: str) -> str:
    """Strip non-allowlisted tags/attrs/protocols from rich text.

    Returns the input unchanged when falsy (empty/None) so callers can assign
    the result back unconditionally.
    """
    if not html:
        return html
    return bleach.clean(
        html,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRS,
        protocols=_ALLOWED_PROTOCOLS,
        strip=True,
    )


class _Headings(HTMLParser):
    """Where the top-level ``h2`` and ``h3`` of a sanitised text begin and end."""

    _VOID = frozenset({'br', 'hr', 'img', 'input', 'wbr', 'col', 'source'})

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=True)
        self._starts = [0]
        # Only \n ends a line for the parser; splitlines() also breaks at U+2028 and the like.
        for line in html.split('\n'):
            self._starts.append(self._starts[-1] + len(line) + 1)
        self._depth = 0
        self._open: dict | None = None
        self.found: list[dict] = []
        self.feed(html)
        self.close()

    def _offset(self) -> int:
        line, column = self.getpos()
        return self._starts[line - 1] + column

    def handle_starttag(self, tag, attrs):
        if tag in self._VOID:
            if tag == 'hr' and self._depth == 0:
                at = self._offset()
                self.found.append(
                    {
                        'tag': 'hr',
                        'title': '',
                        'start': at,
                        'end': at + len(self.get_starttag_text()),
                    }
                )
            return
        if tag in ('h2', 'h3') and self._depth == 0:
            self._open = {'tag': tag, 'title': '', 'start': self._offset()}
        self._depth += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self._VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self._open is not None:
            self._open['title'] += data

    def handle_endtag(self, tag):
        if tag in self._VOID:
            return
        self._depth = max(0, self._depth - 1)
        if self._open is not None and self._depth == 0:
            title = ' '.join(self._open['title'].split())
            if title:
                end = self._offset() + len(f'</{tag}>')
                self.found.append({**self._open, 'title': title, 'end': end})
            self._open = None


def split_sections(html: str | None) -> dict:
    """A sanitised rich text taken apart at its own ``h2`` headings, so a page can set each
    part on its own: ``{'intro': html, 'sections': [{'title', 'html', 'questions',
    'after'}, …]}``.

    A section that is nothing but two or more ``h3`` each with its text is a list of
    questions: ``questions`` holds ``[{'title', 'html'}, …]`` and ``after`` whatever stands
    below a rule under the last answer. ``title`` is plain text (escape it); the rest is
    the text's own markup. A heading inside a quotation or a list cuts nothing.
    """
    html = html or ''
    marks = _Headings(html).found
    tops = [m for m in marks if m['tag'] == 'h2']
    if not tops:
        return {'intro': html, 'sections': []}
    sections = []
    for this, following in zip(tops, [*tops[1:], None], strict=True):
        end = following['start'] if following else len(html)
        inner = [m for m in marks if this['end'] <= m['start'] < end]
        body = html[this['end'] : end]
        sections.append(
            {'title': this['title'], 'html': body, **_questions(html, this, inner, end)}
        )
    return {'intro': html[: tops[0]['start']], 'sections': sections}


def _questions(html: str, heading: dict, inner: list[dict], end: int) -> dict:
    asked = [m for m in inner if m['tag'] == 'h3']
    if len(asked) < 2 or html[heading['end'] : asked[0]['start']].strip():
        return {'questions': [], 'after': ''}
    rule = next((m for m in inner if m['tag'] == 'hr' and m['start'] > asked[-1]['start']), None)
    stop = rule['start'] if rule else end
    out = [
        {'title': m['title'], 'html': html[m['end'] : following['start'] if following else stop]}
        for m, following in zip(asked, [*asked[1:], None], strict=True)
    ]
    return {'questions': out, 'after': html[rule['end'] : end] if rule else ''}
