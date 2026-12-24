"""A book is found by its author, contributors, publisher and series (R16).

Catalog keeps every product's search words (`catalog.search.fulltext`) and asks the
app that owns more of them through `PRODUCT_SEARCH_TEXT`; this is the book app's
answer. A saved book rewrites its product's words, since the product's own save
came first.
"""

from __future__ import annotations

from django.db.models.signals import post_save


def on_product_search_text(value, product=None, **kwargs):
    if product is None:
        return value
    from django.db import DEFAULT_DB_ALIAS  # noqa: PLC0415

    from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415

    # The primary: this runs inside the save that wrote the book.
    book = BookProduct.objects.using(DEFAULT_DB_ALIAS).filter(product_id=product.pk).first()
    if book is None:
        return value
    people = [c.get('name', '') for c in book.contributors or [] if isinstance(c, dict)]
    return [
        *(value or []),
        book.author,
        book.subtitle,
        *people,
        book.publisher,
        book.imprint,
        book.series,
    ]


def _book_saved(sender, instance, raw=False, **kwargs):
    if raw or not instance.product_id:
        return
    from plugins.installed.catalog.search.fulltext import refresh  # noqa: PLC0415

    refresh(instance.product)


def connect() -> None:
    from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415

    post_save.connect(_book_saved, sender=BookProduct, dispatch_uid='book_product.search_text')
