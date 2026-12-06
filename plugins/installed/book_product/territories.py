"""Country groups and copyright terms for the sale-country suggestion (v0.205.0).

Only countries whose term for a literary work is known for certain are listed: the
suggestion never names a country where a book may still be protected. Sources:
- EU: Directive 2006/116/EC art. 1(1), life + 70 (EUR-Lex 32006L0116); the EEA states
  (Iceland, Liechtenstein, Norway) apply it under the EEA Agreement.
- UK: Copyright, Designs and Patents Act 1988 s.12, life + 70.
- Switzerland: URG / LDA art. 29(2)(b), life + 70.
- Spain: Real Decreto Legislativo 1/1996, disposición transitoria cuarta: authors who died
  before 7 December 1987 keep the 1879 law's term, life + 80 (BOE-A-1996-8930).
- France adds 30 years for authors "morts pour la France" (CPI L123-10), which the store
  cannot know; the suggestion's note says so whenever it names France.
"""

from __future__ import annotations

EU = frozenset(
    {
        'AT', 'BE', 'BG', 'HR', 'CY', 'CZ', 'DK', 'EE', 'FI', 'FR', 'DE', 'GR', 'HU', 'IE',
        'IT', 'LV', 'LT', 'LU', 'MT', 'NL', 'PL', 'PT', 'RO', 'SK', 'SI', 'ES', 'SE',
    }
)  # fmt: skip
EEA = EU | {'IS', 'LI', 'NO'}
#: Countries with a life + 70 term (Spain: 80 for some authors, see term_years).
LIFE_PLUS = EEA | {'GB', 'CH'}
#: Shortcuts the country picker expands.
GROUPS = {'EU': EU, 'EEA': EEA}


def term_years(code: str, death_year: int) -> int:
    """Years after the author's death the work stays protected in that country."""
    if code == 'ES' and death_year < 1987:
        return 80
    return 70
