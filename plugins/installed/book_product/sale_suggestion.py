"""Suggest where a book may be sold, from its years (v0.205.0).

Safe in one direction only: it never names a country where the book may still be
protected. Two rules, nothing else:
- US: first published at least 96 years before this year (in 2026: 1930 or earlier),
  unless the book has a translator (a translation has its own publication date).
- Life plus the term: when everyone whose work is in the book (the author, each
  translator and illustrator) died long enough ago, the countries in
  `territories.LIFE_PLUS` whose term has run out.
The merchant decides; this is a help, not legal advice.
"""

from __future__ import annotations

from datetime import date
from typing import NamedTuple

from plugins.installed.book_product import territories
from plugins.installed.book_product.sale_rules import author_death_year

_ROLES = ('translator', 'illustrator')


class Suggestion(NamedTuple):
    countries: tuple[str, ...]
    complete: bool
    note: str


def _first_published(book) -> int | None:
    if book.first_published_year is not None:
        return book.first_published_year
    # An edition is never older than the first publication, so this can only be stricter.
    return book.publication_date.year if book.publication_date else None


def _contributors(book) -> list[dict]:
    out = []
    for entry in book.contributors or []:
        if isinstance(entry, dict) and str(entry.get('role', '')).strip().lower() in _ROLES:
            out.append(entry)
    return out


def _year(raw) -> int | None:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def suggest(book, *, today: date | None = None) -> Suggestion:
    today = today or date.today()
    countries: set[str] = set()
    missing: list[str] = []
    notes: list[str] = []
    people = _contributors(book)

    first = _first_published(book)
    if any(str(p.get('role', '')).strip().lower() == 'translator' for p in people):
        notes.append('US not judged: a translation has its own publication date.')
    elif first is None:
        missing.append('the year it was first published')
    elif first <= today.year - 96:
        countries.add('US')
        notes.append(f'US: first published in {first}.')

    deaths = []
    author_year = author_death_year(book)
    if author_year is None:
        missing.append("the author's death year")
    else:
        deaths.append(author_year)
    for person in people:
        year = _year(person.get('died'))
        if year is None:
            name = str(person.get('name') or person.get('role') or '').strip()
            missing.append(f"{name}'s death year")
        else:
            deaths.append(year)
    if deaths and len(deaths) == 1 + len(people):
        latest = max(deaths)
        free = {
            code
            for code in territories.LIFE_PLUS
            if latest + territories.term_years(code, latest) < today.year
        }
        if free:
            countries |= free
            notes.append(f'Europe: everyone in the book died by {latest}.')
        if 'FR' in free:
            notes.append('France adds 30 years for authors who died for France; check them.')

    if missing:
        notes.append('Missing: ' + ', '.join(missing) + '.')
    notes.append('A suggestion, not legal advice.')
    return Suggestion(tuple(sorted(countries)), not missing, ' '.join(notes))
