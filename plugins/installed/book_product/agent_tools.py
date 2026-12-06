"""Linda's book tools.

`books.render_social_card` draws a book's social card now (social_cards.py),
the same run a product page would queue. It stores a file and records it on
the book, so it is a write and waits for the merchant's yes. Switching the
feature on or changing its look is `settings.set` on the `book_product` app.
"""

from __future__ import annotations

from core.assistant.tools.ecommerce_writes import _require_confirmed
from morpheus.core import ToolError, ToolResult, tool


@tool(
    name='books.render_social_card',
    description=(
        "Draw a book's social card (the 1200x630 image a shared product page shows: "
        'cover, title, author, start of the description) now, by product slug. Nothing is '
        "drawn when the book's card is already current. Shows on the page only while the "
        "book app's `social_cards` setting is on. confirmed=True after the user approves."
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'slug': {'type': 'string'},
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['slug'],
    },
    requires_approval=True,
)
def render_social_card_tool(*, slug: str, confirmed: bool = False) -> ToolResult:
    _require_confirmed(confirmed)
    from django.core.files.storage import default_storage

    from morpheus.core import absolutize
    from plugins.installed.book_product import social_cards
    from plugins.installed.book_product.models import BookProduct

    book = BookProduct.objects.select_related('product').filter(product__slug=slug).first()
    if book is None:
        raise ToolError(f'No book with the product slug {slug!r}')
    outcome = social_cards.render_and_store(book.pk)
    book.refresh_from_db(fields=['social_card', 'social_card_key'])
    url = absolutize(default_storage.url(book.social_card.name)) if book.social_card else ''
    shown = social_cards.enabled()
    return ToolResult(
        output={'product': slug, 'outcome': outcome, 'url': url, 'shown_on_page': shown},
        display=f'Social card for {slug}: {outcome}' + ('' if shown else ' (feature off)'),
    )


# ── Where a book may be sold (v0.205.0) ───────────────────────────────────────
# Public domain is decided country by country, so each book keeps a rule
# (everywhere | only | except, with countries) that the cart and checkout obey.
# The suggestion reads the years (first publication, the author's and any
# translator's or illustrator's death) and only ever errs in the safe direction.

_RULE_SCHEMA = {'type': 'string', 'enum': ['everywhere', 'only', 'except']}


def _book(slug: str):
    from plugins.installed.book_product.models import BookProduct

    book = BookProduct.objects.select_related('product').filter(product__slug=slug).first()
    if book is None:
        raise ToolError(f'No book with the product slug {slug!r}')
    return book


def _suggestion(book) -> dict:
    from plugins.installed.book_product.sale_suggestion import suggest

    result = suggest(book)
    return {'countries': list(result.countries), 'complete': result.complete, 'note': result.note}


@tool(
    name='books.sale_countries',
    description=(
        'Where a book may be sold, by product slug: its rule (everywhere, only, except, or '
        "'' when not set), the countries, the note saying why, and what the years suggest "
        '(a suggestion, not legal advice). A book with no rule is sold everywhere.'
    ),
    scopes=['catalog.read'],
    schema={'type': 'object', 'properties': {'slug': {'type': 'string'}}, 'required': ['slug']},
)
def sale_countries_tool(*, slug: str) -> ToolResult:
    book = _book(slug)
    output = {
        'product': slug,
        'rule': book.sale_rule,
        'countries': list(book.sale_countries or []),
        'note': book.sale_rule_note,
        'suggestion': _suggestion(book),
    }
    return ToolResult(output=output, display=f'{slug}: {book.sale_rule or "not set"}')


@tool(
    name='books.set_sale_countries',
    description=(
        "Set where a book may be sold, by product slug. rule: 'everywhere', 'only' (sold in "
        "the listed countries alone) or 'except' (everywhere but them). countries: ISO codes; "
        "'EU' and 'EEA' stand for their members. The cart and checkout refuse the book "
        'elsewhere at once. confirmed=True after the user approves.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'slug': {'type': 'string'},
            'rule': _RULE_SCHEMA,
            'countries': {'type': 'array', 'items': {'type': 'string'}},
            'note': {'type': 'string'},
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['slug', 'rule'],
    },
    requires_approval=True,
)
def set_sale_countries_tool(
    *, slug: str, rule: str, countries=None, note: str = '', confirmed: bool = False
) -> ToolResult:
    from django.utils import timezone

    from plugins.installed.book_product.sale_admin import parse_countries

    if rule not in ('everywhere', 'only', 'except'):
        raise ToolError("rule must be 'everywhere', 'only' or 'except'.")
    codes, unknown = parse_countries(', '.join(str(c) for c in (countries or [])))
    if unknown:
        raise ToolError(f'Not a country code: {", ".join(unknown)}.')
    if rule == 'except' and not codes:
        raise ToolError("'except' needs at least one country.")
    _require_confirmed(confirmed)
    book = _book(slug)
    book.sale_rule = rule
    book.sale_countries = [] if rule == 'everywhere' else codes
    book.sale_rule_note = (note.strip() or f'Set by Linda on {timezone.localdate().isoformat()}.')[
        :300
    ]
    book.save(update_fields=['sale_rule', 'sale_countries', 'sale_rule_note', 'updated_at'])
    return ToolResult(
        output={'product': slug, 'rule': book.sale_rule, 'countries': book.sale_countries},
        display=f'{slug}: {rule} {", ".join(book.sale_countries)}'.strip(),
    )


def _missing_authors() -> dict[str, int]:
    """Authors of books with no death year anywhere: on the book or the author page."""
    from django.db.models import Count
    from django.utils.text import slugify

    from plugins.installed.book_product.models import BookProduct, BookTaxonomyTerm

    counts = dict(
        BookProduct.objects.filter(author_death_year__isnull=True)
        .exclude(author='')
        .values_list('author')
        .annotate(n=Count('pk'))
        .values_list('author', 'n')
    )
    known = set(
        BookTaxonomyTerm.objects.filter(
            taxonomy='author', death_year__isnull=False, slug__in={slugify(a) for a in counts}
        ).values_list('slug', flat=True)
    )
    return {a: n for a, n in counts.items() if slugify(a) not in known}


@tool(
    name='books.authors_without_death_year',
    description=(
        'Authors whose death year nothing records yet, with how many books each has. '
        'The suggestion of where a book may be sold needs it; enter them with '
        'books.set_author_death_years.'
    ),
    scopes=['catalog.read'],
    schema={'type': 'object', 'properties': {'limit': {'type': 'integer', 'default': 200}}},
)
def authors_without_death_year_tool(*, limit: int = 200) -> ToolResult:
    missing = _missing_authors()
    ranked = sorted(missing.items(), key=lambda item: (-item[1], item[0]))
    authors = [{'author': a, 'books': n} for a, n in ranked[: max(1, min(int(limit), 1000))]]
    return ToolResult(
        output={'authors': authors, 'total': len(missing)},
        display=f'{len(missing)} authors without a death year',
    )


@tool(
    name='books.set_author_death_years',
    description=(
        "Record authors' death years on their author pages, many at once: entries is a list "
        'of {author, year} (a negative year is BCE). Every book by that author reads it. '
        'confirmed=True after the user approves.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'entries': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {'author': {'type': 'string'}, 'year': {'type': 'integer'}},
                    'required': ['author', 'year'],
                },
            },
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['entries'],
    },
    requires_approval=True,
)
def set_author_death_years_tool(*, entries, confirmed: bool = False) -> ToolResult:
    from django.utils.text import slugify

    from plugins.installed.book_product.models import BookTaxonomyTerm

    _require_confirmed(confirmed)
    saved: list[str] = []
    skipped: list[tuple[str, str]] = []
    for entry in entries or []:
        author = str((entry or {}).get('author') or '').strip()
        try:
            year = int((entry or {}).get('year'))
        except (TypeError, ValueError):
            year = None
        if not author or not slugify(author):
            skipped.append((author, 'no author name'))
            continue
        if year is None or not -3000 <= year <= 2100:
            skipped.append((author, 'not a year'))
            continue
        term, _ = BookTaxonomyTerm.objects.get_or_create(
            taxonomy='author', slug=slugify(author), defaults={'name': author}
        )
        term.death_year = year
        term.save(update_fields=['death_year'])
        saved.append(author)
    return ToolResult(
        output={'saved': saved, 'skipped': skipped},
        display=f'{len(saved)} death years saved, {len(skipped)} skipped',
    )


@tool(
    name='books.apply_sale_suggestions',
    description=(
        'Apply the suggestion of where each book may be sold to books with no rule whose '
        'years are all known (books by product slug, or every such book when slugs is '
        'omitted). Books with a rule or a missing year are skipped and named with why. '
        'confirmed=True after the user approves.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'slugs': {'type': 'array', 'items': {'type': 'string'}},
            'confirmed': {'type': 'boolean', 'default': False},
        },
    },
    requires_approval=True,
)
def apply_sale_suggestions_tool(*, slugs=None, confirmed: bool = False) -> ToolResult:
    from plugins.installed.book_product.models import BookProduct
    from plugins.installed.book_product.sale_admin import apply_suggestions
    from plugins.installed.catalog.models import Product

    _require_confirmed(confirmed)
    if slugs:
        products = list(Product.objects.filter(slug__in=list(slugs)).order_by('name'))
    else:
        ids = BookProduct.objects.filter(sale_rule='').values_list('product_id', flat=True)
        products = list(Product.objects.filter(pk__in=list(ids)).order_by('name'))
    result = apply_suggestions(products)
    return ToolResult(
        output=result,
        display=f'{len(result["set"])} set, {len(result["skipped"])} skipped',
    )


@tool(
    name='books.sale_rules_to_review',
    description=(
        'Books to look at: those with no rule of where they may be sold (sold everywhere '
        'until one is set), and those sold only in some countries where the years now '
        'suggest more.'
    ),
    scopes=['catalog.read'],
    schema={'type': 'object', 'properties': {'limit': {'type': 'integer', 'default': 200}}},
)
def sale_rules_to_review_tool(*, limit: int = 200) -> ToolResult:
    from plugins.installed.book_product.models import BookProduct
    from plugins.installed.book_product.sale_suggestion import suggest

    cap = max(1, min(int(limit), 1000))
    books = BookProduct.objects.select_related('product').order_by('product__name')
    not_set = [
        {'slug': b.product.slug, 'name': b.product.name, 'suggestion': _suggestion(b)}
        for b in books.filter(sale_rule='')[:cap]
    ]
    more = []
    for book in books.filter(sale_rule='only'):
        extra = set(suggest(book).countries) - set(book.sale_countries or [])
        if extra:
            more.append(
                {'slug': book.product.slug, 'name': book.product.name, 'more': sorted(extra)}
            )
        if len(more) >= cap:
            break
    return ToolResult(
        output={'not_set': not_set, 'suggestion_allows_more': more},
        display=f'{len(not_set)} not set, {len(more)} could be sold in more countries',
    )
