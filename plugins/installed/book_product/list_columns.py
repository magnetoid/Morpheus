"""The dashboard product list's Author, Genres and Sold in columns (PRODUCT_LIST_COLUMNS).

A book is filed by genre, not by catalog category (Genre replaced the old
category-as-genre), so on a book store the list's Category column is empty and the
genres are what a merchant looks for. The columns show only on a page that lists a
book, and leave with the app when it is switched off.
"""

from __future__ import annotations


def annotate(products) -> bool:
    """Set ``book_author`` and ``book_genres`` on each product; True when any is a book.

    Two queries for the whole page (the books, then their genres), never one per row.
    """
    from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415

    books = {
        b.product_id: b
        for b in BookProduct.objects.filter(product_id__in=[p.pk for p in products])
        .only(
            'product_id',
            'author',
            'sale_rule',
            'sale_countries',
            'first_published_year',
            'author_death_year',
            'publication_date',
            'contributors',
        )
        .prefetch_related('genres')
    }
    _attach_author_years(books.values())
    for p in products:
        book = books.get(p.pk)
        p.book_author = book.author if book else ''
        p.book_genres = [g.name for g in book.genres.all() if g.is_active] if book else []
        p.book_sold_in, p.book_sale_more = _sold_in(book) if book else ('', False)
    return bool(books)


def _attach_author_years(books) -> None:
    """One query for the author pages' death years, and only when a book has an
    `only` rule (the one the "suggestion allows more" marker is about)."""
    from django.utils.text import slugify  # noqa: PLC0415

    from plugins.installed.book_product.models import BookTaxonomyTerm  # noqa: PLC0415

    wanted = [b for b in books if b.sale_rule == 'only' and b.author_death_year is None]
    if not wanted:
        return
    years = dict(
        BookTaxonomyTerm.objects.filter(
            taxonomy='author', slug__in={slugify(b.author) for b in wanted if b.author}
        ).values_list('slug', 'death_year')
    )
    for book in wanted:
        book._author_term_year = years.get(slugify(book.author)) if book.author else None


def _sold_in(book) -> tuple[str, bool]:
    """The cell's text, and whether today's suggestion allows countries the rule does not."""
    countries = ', '.join(book.sale_countries or [])
    if book.sale_rule == 'everywhere':
        return 'Everywhere', False
    if book.sale_rule == 'except':
        return f'Everywhere except {countries}', False
    if book.sale_rule != 'only':
        return 'Not set', False
    from plugins.installed.book_product.sale_suggestion import suggest  # noqa: PLC0415

    more = bool(set(suggest(book).countries) - set(book.sale_countries or []))
    return (f'Only {countries}' if countries else 'Nowhere yet'), more


def on_product_list_columns(value, products=None, **_):
    if not products or not annotate(products):
        return value
    value.append(
        {
            'key': 'author',
            'label': 'Author',
            'cell_template': 'book_product/_list_author_cell.html',
            'order': 20,
        }
    )
    value.append(
        {
            'key': 'genres',
            'label': 'Genres',
            'cell_template': 'book_product/_list_genres_cell.html',
            'order': 21,
        }
    )
    from django.urls import reverse  # noqa: PLC0415

    value.append(
        {
            'key': 'sold_in',
            'label': 'Sold in',
            'cell_template': 'book_product/_list_sold_in_cell.html',
            'order': 22,
            'bulk_action': {
                'label': 'Apply the suggestion',
                'icon': 'wand-2',
                'url': reverse('book_product_dashboard:apply_sale_suggestions'),
                'field': 'ids',
            },
        }
    )
    return value
