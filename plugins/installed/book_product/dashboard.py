"""Dashboard product-edit integration for Book Product.

`book_product.plugin` contributes the Book details card via the
PRODUCT_FORM_CARDS hook and persists it via PRODUCT_FORM_SAVED — these helpers
supply that card's context (`book_widget_context`) and save logic
(`save_book_fields`). All wiring lives in the owning plugin, so disabling
book_product removes the card (its hook handlers aren't registered) with no
dangling import in admin_dashboard (ADR 0023).
"""

from __future__ import annotations

from typing import Any

# Book fields read straight off the POST as strings.
_TEXT_FIELDS = (
    'author',
    'subtitle',
    'publisher',
    'imprint',
    'edition',
    'language',
    'series',
    'series_position',
    'synopsis',
    'binding',
    'print_type',
    'paper_type',
)
_INT_FIELDS = ('page_count', 'width_mm', 'height_mm', 'spine_mm', 'weight_g')


def book_widget_context(product) -> dict[str, Any]:
    """Context for the 'Book details' card on the product-edit page."""
    from django.utils.text import slugify  # noqa: PLC0415

    from plugins.installed.book_product import covers  # noqa: PLC0415
    from plugins.installed.book_product.models import (  # noqa: PLC0415
        BookProduct,
        Genre,
        PaperType,
        PrintType,
        Topic,
    )

    book = BookProduct.objects.filter(product=product).first()
    cover = book.cover_pdf if book and book.cover_pdf else None
    selected_genres = {str(i) for i in book.genres.values_list('id', flat=True)} if book else set()
    selected_topics = {str(i) for i in book.topics.values_list('id', flat=True)} if book else set()
    return {
        'book': book,
        'print_types': PrintType.choices,
        'paper_types': PaperType.choices,
        'facets': _facets(book, slugify) if book else [],
        'all_genres': list(Genre.objects.filter(is_active=True)),
        'all_topics': list(Topic.objects.filter(is_active=True)),
        'selected_genre_ids': selected_genres,
        'selected_topic_ids': selected_topics,
        'identifiers': _book_identifiers(product),
        # The cover uploader (admin_dashboard/_media_field.html): a PDF shows as a named file.
        'cover_accept': covers.ACCEPT,
        'cover_max_mb': covers.MAX_BYTES // (1024 * 1024),
        'cover_note': (
            'Drag a PDF, PNG or JPG anywhere here or click the tile. '
            f'Up to {covers.MAX_BYTES // (1024 * 1024)} MB. Saved with the form.'
        ),
        'cover_is_document': bool(cover) and book.cover_type == 'pdf',
        'cover_name': cover.name.rsplit('/', 1)[-1] if cover else '',
        **_sale_context(product, book),
    }


def _sale_context(product, book) -> dict[str, Any]:
    """The card's "Where it may be sold" section (v0.205.0)."""
    from django.urls import reverse  # noqa: PLC0415

    from plugins.installed.book_product.models import SALE_RULE_CHOICES  # noqa: PLC0415
    from plugins.installed.book_product.sale_rules import author_death_year  # noqa: PLC0415

    term_year = None
    if book is not None and book.author_death_year is None:
        term_year = author_death_year(book)
    people = [
        {'index': i, 'name': p.get('name', ''), 'role': p.get('role', ''), 'died': p.get('died')}
        for i, p in enumerate((book.contributors if book else None) or [])
        if isinstance(p, dict)
        and str(p.get('role', '')).strip().lower() in ('translator', 'illustrator')
    ]
    return {
        'sale_rules': SALE_RULE_CHOICES,
        'sale_countries_text': ', '.join((book.sale_countries or []) if book else []),
        'sale_author_term_year': term_year,
        'sale_people': people,
        'sale_suggest_url': reverse('book_product_dashboard:sale_suggestion', args=[product.pk])
        if getattr(product, 'pk', None)
        else '',
    }


def _book_identifiers(product) -> dict[str, str]:
    """Current ISBN / OCLC / Open Library values for the edit form. ISBN-13
    lives in the 'identifiers' metafield namespace (the canonical store read by
    the storefront + Product JSON-LD); OCLC + Open Library work id live in
    'book' (reconciliation signals for the Book graph)."""
    from plugins.installed.metafields.models import Metafield  # noqa: PLC0415

    out = {'isbn13': '', 'oclc': '', 'openlibrary': ''}
    try:
        ident = Metafield.objects.for_obj(product, ns='identifiers') or {}
        out['isbn13'] = str(ident.get('identifiers.isbn13') or ident.get('isbn13') or '')
        book_ns = Metafield.objects.for_obj(product, ns='book') or {}
        out['oclc'] = str(book_ns.get('book.oclc') or book_ns.get('oclc') or '')
        out['openlibrary'] = str(
            book_ns.get('book.openlibrary') or book_ns.get('openlibrary') or ''
        )
    except Exception:  # noqa: BLE001, S110 — metafields optional; blank form is fine
        pass
    return out


def _save_book_identifiers(product, post) -> None:
    """Persist ISBN-13 / OCLC / Open Library work id from the book card.

    ISBN-13 → 'identifiers' (canonical, drives Product JSON-LD); OCLC + Open
    Library → 'book' (Book-graph reconciliation). Blank clears the value.
    """
    from plugins.installed.metafields.models import Metafield  # noqa: PLC0415

    for ns, key in (('identifiers', 'isbn13'), ('book', 'oclc'), ('book', 'openlibrary')):
        if key not in post:
            continue
        val = (post.get(key) or '').strip()
        if val:
            Metafield.objects.set(product, namespace=ns, key=key, value=val)
        else:
            Metafield.objects.delete_for(product, namespace=ns, key=key)


def _facets(book, slugify) -> list[dict]:
    """The category-style facet pages this book appears on (label, value, url)."""
    out: list[dict] = []
    for genre in book.genres.all():
        out.append({'label': 'Genre', 'value': genre.name, 'url': f'/genre/{genre.slug}/'})
    for topic in book.topics.all():
        out.append({'label': 'Topic', 'value': topic.name, 'url': f'/topic/{topic.slug}/'})
    if book.author:
        out.append(
            {'label': 'Author', 'value': book.author, 'url': f'/author/{slugify(book.author)}/'}
        )
    if book.publisher:
        out.append(
            {
                'label': 'Publisher',
                'value': book.publisher,
                'url': f'/publisher/{slugify(book.publisher)}/',
            }
        )
    if book.series:
        out.append(
            {'label': 'Series', 'value': book.series, 'url': f'/series/{slugify(book.series)}/'}
        )
    if book.imprint:
        out.append(
            {'label': 'Imprint', 'value': book.imprint, 'url': f'/imprint/{slugify(book.imprint)}/'}
        )
    from plugins.installed.book_product.facets import value_facet_url  # noqa: PLC0415

    # A free-text value (one book stores 'PDF report') has no page to appear on.
    format_url = value_facet_url('format', book.print_type)
    if format_url:
        out.append({'label': 'Format', 'value': book.get_print_type_display(), 'url': format_url})
    language_url = value_facet_url('language', book.language)
    if language_url:
        out.append({'label': 'Language', 'value': book.language, 'url': language_url})
    return out


def _apply_translation_of(book, raw) -> None:
    """Link a language edition to the ORIGINAL work by product slug.

    Fail-soft: an unknown slug links nothing; an empty value unlinks; pointing
    at self is ignored; pointing at another translation resolves to its
    original so the edition graph stays one level deep."""
    from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415

    slug = (raw or '').strip()
    if not slug:
        book.translation_of = None
        return
    target = (
        BookProduct.objects.filter(product__slug=slug)
        .exclude(pk=book.pk)
        .select_related('translation_of')
        .first()
    )
    if target is not None:
        book.translation_of = target.translation_of or target


def save_book_fields(product, post, files=None, request=None) -> None:
    """Upsert the BookProduct from the product form's book.* inputs.

    Only touches the DB when the book card was submitted (a `book_submitted`
    hidden marker) or a row already exists — so a plain product save never
    creates an empty BookProduct.
    """
    from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415

    has_row = BookProduct.objects.filter(product=product).exists()
    if not has_row and not post.get('book_submitted'):
        return

    book, _ = BookProduct.objects.get_or_create(product=product)

    for field in _TEXT_FIELDS:
        if field in post:
            setattr(book, field, (post.get(field) or '').strip())

    for field in _INT_FIELDS:
        if field in post:
            raw = (post.get(field) or '').strip()
            setattr(book, field, int(raw) if raw.isdigit() else None)

    if 'publication_date' in post:
        raw = (post.get('publication_date') or '').strip()
        book.publication_date = _parse_date(raw)

    _save_cover(book, post, files, request)

    if 'translation_of' in post:
        _apply_translation_of(book, post.get('translation_of'))

    if post.get('book_sale_submitted'):
        save_sale_fields(book, post, request=request)

    book.save()

    if post.get('book_submitted'):
        _save_book_identifiers(product, post)

    # Curated taxonomies — only when the book card was submitted, so a plain
    # product save never clears them. An empty list = the merchant unchecked all.
    # `getlist` exists on a QueryDict (real request.POST); a plain dict (some
    # callers/tests) can't carry multi-value fields, so skip M2M for it.
    if post.get('book_submitted') and hasattr(post, 'getlist'):
        book.genres.set(post.getlist('genres'))
        book.topics.set(post.getlist('topics'))


def save_sale_fields(book, post, request=None) -> None:
    """The card's "Where it may be sold" section (v0.205.0), only when it was posted
    (``book_sale_submitted``), so a form without it never clears a rule."""
    from datetime import date  # noqa: PLC0415

    from plugins.installed.book_product.sale_admin import (  # noqa: PLC0415
        _year,
        parse_countries,
        read_person,
    )

    book.first_published_year = _year(post.get('book_first_published_year'))
    book.author_death_year = _year(post.get('book_author_death_year'))
    people = []
    for i, entry in enumerate(book.contributors or []):
        key = f'book_contributor_died_{i}'
        if post.get(f'book_contributor_name_{i}') == '':
            continue  # the name was cleared: not in this book
        if isinstance(entry, dict) and key in post:
            name = (post.get(f'book_contributor_name_{i}') or entry.get('name', '')).strip()[:200]
            people.append({**entry, 'name': name, 'died': _year(post.get(key))})
        else:
            people.append(entry)
    person = read_person(post, 'book_person_')
    book.contributors = [*people, person] if person else people

    rule = (post.get('book_sale_rule') or '').strip()
    rule = rule if rule in ('everywhere', 'only', 'except') else ''
    codes, unknown = parse_countries(post.get('book_sale_countries', ''))
    problem = ''
    if rule in ('only', 'except') and unknown:
        problem = f'not a country: {", ".join(unknown)}'
    elif rule == 'except' and not codes:
        problem = 'name at least one country it is not sold in'
    if problem:
        # Saving the rest would sell the book where the merchant meant to stop it.
        if request is not None:
            from django.contrib import messages  # noqa: PLC0415

            messages.error(request, f'Where the book may be sold was not changed: {problem}.')
        return
    if rule == 'everywhere' or not rule:
        codes = []
    changed = (rule, codes) != (book.sale_rule, sorted(book.sale_countries or []))
    note = (post.get('book_sale_rule_note') or '').strip()[:300]
    if note:
        book.sale_rule_note = note
    elif changed:
        book.sale_rule_note = f'Set by hand on {date.today().isoformat()}.' if rule else ''
    book.sale_rule = rule
    book.sale_countries = codes


def _save_cover(book, post, files, request) -> None:
    """The cover upload (a PDF, PNG or JPG), checked first; the uploader's X clears it.

    A file that fails the check is not stored, the cover it would have replaced
    stays, and the merchant is told why (the browser refuses most such files first).
    """
    from plugins.installed.book_product.covers import check_upload  # noqa: PLC0415

    upload = files.get('cover_pdf') if files else None
    if upload:
        problem = check_upload(upload)
        if not problem:
            book.cover_pdf = upload
        elif request is not None:
            from django.contrib import messages  # noqa: PLC0415

            messages.warning(request, f'The cover was not saved: {problem}')
    elif post.get('cover_pdf-clear'):
        book.cover_pdf = None


def _parse_date(raw: str):
    if not raw:
        return None
    from datetime import datetime  # noqa: PLC0415

    for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%d.%m.%Y'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None
