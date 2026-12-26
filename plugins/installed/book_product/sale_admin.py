"""Entering where a book may be sold, on the dashboard (v0.205.0).

The book card saves it with the product form (dashboard.save_sale_fields); this module
holds the card's Suggest endpoint and the product list's "Apply the suggestion" action,
which Linda's `books.apply_sale_suggestions` shares (`apply_suggestions`).
"""

from __future__ import annotations

import re
from datetime import date

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpRequest, HttpResponseRedirect, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from core.authz import require_capability
from core.utils.countries import country_choices, normalise_country
from plugins.installed.book_product import territories

AGENT_TOOLS = {
    'apply_view': 'books.apply_sale_suggestions',
}


#: The years a card, an author page or Linda may enter (the columns are small integers).
YEARS = (-3000, 2100)


def parse_countries(text: str) -> tuple[list[str], list[str]]:
    """Countries typed into the card, by code, English name or group (``US, Canada``
    or ``EU GB``): the sorted codes, and what was none of them."""
    choices = country_choices('en')
    known = {code for code, _ in choices}
    names = {name.casefold(): code for code, name in choices}

    def read(piece: str) -> set[str]:
        group = territories.GROUPS.get(piece.upper())
        if group:
            return set(group)
        code = names.get(' '.join(piece.casefold().split())) or normalise_country(piece)
        return {code} if code in known else set()

    codes: set[str] = set()
    unknown: list[str] = []
    for part in re.split(r'[,;\n]+', str(text or '')):
        # A whole part may be a name of several words; else it is a list by spaces.
        whole = read(part.strip()) if part.strip() else set()
        codes |= whole
        for token in [] if whole else part.split():
            found = read(token)
            codes |= found
            if not found:
                unknown.append(token)
    return sorted(codes), unknown


def _year(raw) -> int | None:
    try:
        year = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return year if YEARS[0] <= year <= YEARS[1] else None


PERSON_ROLES = ('translator', 'illustrator')


def read_person(get, prefix: str) -> dict | None:
    """The translator or illustrator typed into the card's empty row, or None."""
    name = (get.get(f'{prefix}name') or '').strip()[:200]
    role = (get.get(f'{prefix}role') or '').strip().lower()
    if not name or role not in PERSON_ROLES:
        return None
    return {'role': role, 'name': name, 'died': _year(get.get(f'{prefix}died'))}


def apply_suggestions(products, *, today: date | None = None) -> dict:
    """Write the suggestion on each book with no rule whose years are all known.

    Returns ``{'set': [names], 'skipped': [(name, reason)]}``.
    """
    from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415
    from plugins.installed.book_product.sale_suggestion import suggest  # noqa: PLC0415

    books = {b.product_id: b for b in BookProduct.objects.filter(product__in=list(products))}
    done: list[str] = []
    skipped: list[tuple[str, str]] = []
    for product in products:
        book = books.get(product.pk)
        if book is None:
            skipped.append((product.name, 'not a book'))
            continue
        if book.sale_rule:
            skipped.append((product.name, 'already has a rule'))
            continue
        result = suggest(book, today=today)
        if not result.complete:
            skipped.append((product.name, result.note))
            continue
        book.sale_rule = 'only'
        book.sale_countries = list(result.countries)
        book.sale_rule_note = result.note[:300]
        book.save(update_fields=['sale_rule', 'sale_countries', 'sale_rule_note', 'updated_at'])
        done.append(product.name)
    return {'set': done, 'skipped': skipped}


@staff_member_required
@require_capability('catalog.read')
@require_GET
def suggestion_json(request: HttpRequest, product_id) -> JsonResponse:
    """The suggestion for the card's unsaved years (``first``, ``death``, ``died_<i>``)."""
    from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415
    from plugins.installed.book_product.sale_suggestion import suggest  # noqa: PLC0415

    book = BookProduct.objects.filter(product_id=product_id).first() or BookProduct(
        product_id=product_id
    )
    get = request.GET
    if 'author' in get:
        book.author = get.get('author', '').strip()
    if 'first' in get:
        book.first_published_year = _year(get.get('first'))
    if 'death' in get:
        book.author_death_year = _year(get.get('death'))
    people = [dict(p) if isinstance(p, dict) else p for p in (book.contributors or [])]
    for i, person in enumerate(people):
        if isinstance(person, dict) and f'died_{i}' in get:
            person['died'] = _year(get.get(f'died_{i}'))
    person = read_person(get, 'person_')
    book.contributors = [*people, person] if person else people
    result = suggest(book)
    return JsonResponse(
        {'countries': list(result.countries), 'complete': result.complete, 'note': result.note}
    )


@staff_member_required
@require_capability('catalog.write')
@require_POST
def apply_view(request: HttpRequest) -> HttpResponseRedirect:
    from plugins.installed.catalog.models import Product  # noqa: PLC0415

    ids = request.POST.getlist('ids')
    products = list(Product.objects.filter(pk__in=ids)) if ids else []
    if not products:
        messages.warning(request, 'No products selected.')
        return HttpResponseRedirect('/dashboard/products/')
    result = apply_suggestions(products)
    text = f'{len(result["set"])} set, {len(result["skipped"])} skipped'
    if result['skipped']:
        reasons = '; '.join(f'{name}: {why}' for name, why in result['skipped'][:5])
        text += f' ({reasons})'
    messages.success(request, text[:600])
    return HttpResponseRedirect('/dashboard/products/')
