"""What the dashboard's search box asks every app, and the matching they share.

The search box (``admin_dashboard/views_split/palette.py``) fires
``DASHBOARD_SEARCH``; each app answers with the records it owns: a few rows its
database matches (``matching()``), each made into a hit with ``hit()``. The shell
lists the dashboard's pages, the apps, their settings fields and the emails
itself, and ranks every hit by ``score()``.

Text the store keeps in Python (page names, settings, guides) folds case and
accents and forgives one typo in a word of five letters or more. A database row
matches each word in any of the ``fields`` its app names, accents and case aside
(a pattern spells the accents out: the databases the stores run cannot fold them
without an extension), then in its longer ``text``, which is quoted in the hit and
ranks below a name.

A record with no page of its own opens its list showing just that record:
``one()`` writes that address and ``only()`` narrows the list's rows to it.
"""

from __future__ import annotations

import re
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar

from django.core.exceptions import ValidationError
from django.db.models import Q

#: Rows a section shows; an app is asked for one more, so the box knows there are more.
LIMIT = 5
_rows: ContextVar[int] = ContextVar('dashboard_search_rows', default=LIMIT + 1)
#: A record the database matched ranks at least this well, whatever its label says.
RECORD_FLOOR = 30
#: One found only by the text inside it.
TEXT_FLOOR = 20
#: Letters a query must have before text inside records is read.
_MIN_TEXT_QUERY = 3
_SNIPPET = 90
#: A plain letter and the accented ones a store's languages write for it.
_ACCENTED = {
    'a': 'àáâãäåāąă',
    'c': 'çćč',
    'd': 'đď',
    'e': 'èéêëēęě',
    'g': 'ğ',
    'i': 'ìíîïī',
    'l': 'ł',
    'n': 'ñńň',
    'o': 'òóôõöøő',
    'r': 'ř',
    's': 'śšşș',
    't': 'ťţț',
    'u': 'ùúûüűů',
    'y': 'ýÿ',
    'z': 'źžż',
}
_TOKEN = re.compile(r'\w+')


def fold(text) -> str:
    """Lower case without accents: ``Čokolada`` and ``cokolada`` are one word."""
    decomposed = unicodedata.normalize('NFKD', str(text or ''))
    plain = ''.join(c for c in decomposed if not unicodedata.combining(c))
    return plain.casefold().replace('đ', 'd')


def words(query: str) -> list[str]:
    return fold(query).split()


def _one_edit(a: str, b: str) -> bool:
    """``a`` and ``b`` differ by one letter added, dropped or changed, or by two
    neighbouring letters swapped."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [i for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y]
        if len(diff) == 1:
            return True
        return (
            len(diff) == 2  # a swap is two letters
            and diff[1] == diff[0] + 1
            and (a[diff[0]], a[diff[1]]) == (b[diff[1]], b[diff[0]])
        )
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = 0
    while i < len(short) and short[i] == long_[i]:
        i += 1
    return short[i:] == long_[i + 1 :]


def _near(word: str, tokens: list[str]) -> bool:
    """``word`` is a typo of the start of one of ``tokens`` ("audiobok" of
    "audiobooks")."""
    n = len(word)
    if n < 5:
        return False
    for token in tokens:
        if len(token) < n - 1:
            continue
        if any(_one_edit(word, token[:k]) for k in (n - 1, n, n + 1)):
            return True
    return False


def score(query_words: list[str], label, *more) -> int:  # noqa: PLR0911 — one return per rank
    """How well ``label``, then the text in ``more``, answers the words: 100 for the
    label itself, down to 15 for a typo; 0 when a word is nowhere."""
    if not query_words:
        return 0
    head = fold(label)
    phrase = ' '.join(query_words)
    if head == phrase:
        return 100
    if head.startswith(phrase):
        return 85
    head_tokens = _TOKEN.findall(head)
    if all(any(t.startswith(w) for t in head_tokens) for w in query_words):
        return 70
    if all(w in head for w in query_words):
        return 55
    body = ' '.join([head, *(fold(m) for m in more if m)])
    if all(w in body for w in query_words):
        return 35
    tokens = _TOKEN.findall(body)
    if all(w in body or _near(w, tokens) for w in query_words):
        return 15
    return 0


def limit() -> int:
    """How many rows an app lists per kind of record now."""
    return _rows.get()


@contextmanager
def rows(count: int):
    """Ask every app for up to ``count`` rows ("More in …")."""
    token = _rows.set(count)
    try:
        yield
    finally:
        _rows.reset(token)


def _pattern(word: str) -> str:
    """``word`` as a regular expression that takes its letters with any accent."""
    out = []
    for letter in fold(word):
        accented = _ACCENTED.get(letter)
        out.append(
            f'[{letter}{letter.upper()}{accented}{accented.upper()}]'
            if accented
            else re.escape(letter)
        )
    return ''.join(out)


def matching(query: str, fields, text=()) -> Q:
    """Rows where every word of ``query`` is in one of ``fields`` (accents aside)
    or of ``text`` (as typed); a leading ``#`` is dropped, so "#1042" finds order
    1042."""
    condition = Q()
    for word in (w.lstrip('#') for w in query.split()):
        if not word:
            continue
        either = Q()
        for field in fields:
            either |= (
                Q(**{f'{field}__icontains': word})
                if word.isdigit()
                else Q(**{f'{field}__iregex': _pattern(word)})
            )
        for field in text:
            either |= Q(**{f'{field}__icontains': word})
        condition &= either
    return condition


def _values(row, path: str):
    """What ``path`` (``items__product_name``) holds on ``row``: a relation to many
    gives each of its rows' values."""
    head, _, rest = path.partition('__')
    value = row.get(head) if isinstance(row, dict) else getattr(row, head, None)
    if not rest:
        return [value] if value else []
    if hasattr(value, 'all'):
        return [v for child in value.all()[:50] for v in _values(child, rest)]
    return _values(value, rest) if value is not None else []


def clipped(value) -> str:
    """The start of a long or HTML text, for a label."""
    from core.text import clip, plain_text

    return clip(plain_text(str(value or '')), _SNIPPET)


def _snippet(row, text, query_words) -> str:
    """The words around the first match inside ``row``'s text."""
    from core.text import plain_text

    for path in text:
        for value in _values(row, path):
            body = ' '.join(plain_text(str(value)).split())
            folded = fold(body)
            at = min((p for p in (folded.find(w) for w in query_words) if p >= 0), default=-1)
            if at < 0:
                continue
            start = max(0, at - _SNIPPET // 3)
            if start:
                start = body.find(' ', start, at) + 1 or start
            cut = body[start : start + _SNIPPET]
            return ('…' if start else '') + cut + ('…' if start + _SNIPPET < len(body) else '')
    return ''


def add(
    value: list,
    rows,
    query: str,
    query_words: list[str] | None,
    *,
    fields,
    section: str,
    kind: str,
    label,
    url,
    hint=None,
    icon: str = 'circle',
    capability: str = '',
    text=(),
) -> list:
    """Append to ``value`` the first rows of ``rows`` (a model or a queryset) where
    every word of ``query`` is in one of ``fields``, then those that only have it in
    their longer ``text``, with the passage quoted. ``label``, ``url`` and ``hint``
    take a row."""
    condition = matching(query, fields)
    if not condition:  # nothing but "#": no word to look for
        return value
    queryset = rows._default_manager.all() if isinstance(rows, type) else rows
    most = limit()
    found: dict = {}
    # Matched in a subquery: a join to many (an order's items) repeats its row, and one
    # order with thirty items would fill the limit by itself.
    for row in queryset.filter(pk__in=queryset.order_by().filter(condition).values('pk'))[:most]:
        found[row.pk] = (row, False)
    if text and len(found) < most and len(query.replace(' ', '')) >= _MIN_TEXT_QUERY:
        inside = queryset.order_by().filter(matching(query, fields, text)).values('pk')
        rest = queryset.exclude(pk__in=list(found)).filter(pk__in=inside)
        for row in rest[: most - len(found)]:
            found[row.pk] = (row, True)
    for row, quoted in found.values():
        made = hit(
            section=section,
            kind=kind,
            label=label(row),
            url=url(row),
            hint=hint(row) if hint else '',
            icon=icon,
            capability=capability,
            query_words=query_words,
            floor=TEXT_FLOOR if quoted else RECORD_FLOOR,
        )
        if quoted and (passage := _snippet(row, text, query_words or words(query))):
            made['hint'] = ' · '.join(x for x in (made['hint'], f'“{passage}”') if x)
        value.append(made)
    return value


def create(value: list, query_words, label: str, url: str, *, capability: str = '') -> list:
    """Append a "New …" page when the words ask for it ("new coupon", "add coupon")."""
    asked = score(query_words or [], label, 'create add make')
    if asked:
        value.append(
            {
                'section': 'Create',
                'kind': 'create',
                'label': label,
                'hint': '',
                'url': url,
                'icon': 'plus',
                'capability': capability,
                'score': asked,
            }
        )
    return value


def settings(
    value: list, query_words, schema: dict | None, *, title: str, url: str, prefix: str, also=''
) -> list:
    """Append every field of a settings ``schema`` the words name, by its label,
    description, key or one of its choices, linked to the field itself
    (``#f-<prefix>-<key>``). ``title`` and ``also`` narrow ("audiobooks voice") but
    never list a field on their own."""
    for key, prop in ((schema or {}).get('properties') or {}).items():
        field = prop.get('title') or key.replace('_', ' ').title()
        choices = ' '.join(str(c).replace('_', ' ') for c in prop.get('enum') or ())
        own = (field, prop.get('description') or '', key.replace('_', ' '), choices)
        if not any(score([w], *own) for w in query_words or []):
            continue
        asked = score(query_words, *own, title, also)
        if asked:
            value.append(
                {
                    'section': 'Settings',
                    'kind': 'setting',
                    'label': field,
                    'hint': f'{title} settings',
                    'url': f'{url}#f-{prefix}-{key}',
                    'icon': 'sliders-horizontal',
                    'capability': '',
                    'score': asked,
                }
            )
    return value


def one(path: str, row) -> str:
    """The address of list page ``path`` showing only ``row``."""
    return f'{path}{"&" if "?" in path else "?"}only={row.pk}'


def only(request, queryset):
    """``queryset`` narrowed to the row ``?only=`` names, for a list page the search
    links to; the whole list when it names none, or one that is gone."""
    asked = (request.GET.get('only') or '').strip()
    if not asked or request.method != 'GET':
        return queryset
    try:
        narrowed = queryset.filter(pk=asked)
        if narrowed.exists():
            request.search_only = True  # base.html offers the whole list
            return narrowed
    except (ValueError, ValidationError):
        pass
    return queryset


def hit(
    *,
    section: str,
    kind: str,
    label,
    url: str,
    icon: str = 'circle',
    hint='',
    capability: str = '',
    query_words: list[str] | None = None,
    floor: int = RECORD_FLOOR,
) -> dict:
    """One search result. ``capability`` is what the page it opens needs, so a
    staff member who may not open it never sees it."""
    label, hint = str(label or '—'), str(hint or '')
    return {
        'section': section,
        'kind': kind,
        'label': label,
        'hint': hint,
        'url': url,
        'icon': icon,
        'capability': capability,
        'score': max(score(query_words or [], label, hint), floor),
    }
