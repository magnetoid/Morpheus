"""A book's answer to PRODUCT_SALE_COUNTRIES, and the years it is judged by (v0.205.0)."""

from __future__ import annotations

from django.utils.text import slugify

from core.sale_countries import RULES, SaleRule
from core.utils.countries import normalise_country


def on_product_sale_countries(value, product_id=None, **_):
    from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415

    if not product_id:
        return value
    row = (
        BookProduct.objects.filter(product_id=product_id)
        .values('sale_rule', 'sale_countries')
        .first()
    )
    if not row or row['sale_rule'] not in RULES:
        return value
    codes = {normalise_country(c) for c in row['sale_countries'] or []}
    return SaleRule(row['sale_rule'], frozenset(c for c in codes if c))


_UNSET = object()


def author_death_year(book) -> int | None:
    """The book's own year, else the author page's (keyed like /author/<slug>/)."""
    if book.author_death_year is not None:
        return book.author_death_year
    cached = getattr(book, '_author_term_year', _UNSET)  # list_columns reads them in one query
    if cached is not _UNSET:
        return cached
    if not (book.author or '').strip():
        return None
    from plugins.installed.book_product.models import BookTaxonomyTerm  # noqa: PLC0415

    return (
        BookTaxonomyTerm.objects.filter(taxonomy='author', slug=slugify(book.author))
        .values_list('death_year', flat=True)
        .first()
    )
