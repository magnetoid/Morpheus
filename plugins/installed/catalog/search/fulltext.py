"""Full-text product search: one rule for the shop, GraphQL and the agents (R16).

Every product keeps a folded copy of its words in ``Product.search_text`` (case,
accents and Serbian Cyrillic folded, so "cokolada" finds "Čokolada") and, on Postgres,
a weighted ``search_vector`` over the same folded words with a GIN index:

- A: the name, the SKU and the variants' SKUs;
- B: the short description, and what an app adds through ``PRODUCT_SEARCH_TEXT``
  (the book app: author, contributors, publisher, series);
- C: the description, the tags, the category and the variants' names.

``refresh(product)`` rewrites both on every save that can change them (``signals.py``),
``refresh_all()`` runs after the release that adds them (``CatalogPlugin.on_upgrade``)
and nightly, since tags and ``QuerySet.update()`` skip the save.

``search(qs, query)`` keeps the products whose words start with every typed word (or
whose SKU is the query, or whose id the caller adds in ``also``) and annotates
``search_rank``; ``catalog.listing.narrow`` sorts by it when nothing else is chosen.
Postgres matches with a prefix ``tsquery`` against the vector and ranks with
``ts_rank``; elsewhere each word must appear in ``search_text`` and a name match
ranks first.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Iterable

from django.db import connection, transaction
from django.db.models import Case, F, FloatField, Q, Value, When
from django.db.models.functions import Coalesce

logger = logging.getLogger('morpheus.catalog.search')

#: At most this many words of a query are matched.
MAX_WORDS = 8
_DESCRIPTION_CHARS = 20_000
#: The fields a save can change the search words with.
TEXT_FIELDS = frozenset({'name', 'sku', 'short_description', 'description', 'category'})

_CYRILLIC = str.maketrans(
    {
        'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'ђ': 'dj', 'е': 'e', 'ж': 'z',
        'з': 'z', 'и': 'i', 'ј': 'j', 'к': 'k', 'л': 'l', 'љ': 'lj', 'м': 'm', 'н': 'n',
        'њ': 'nj', 'о': 'o', 'п': 'p', 'р': 'r', 'с': 's', 'т': 't', 'ћ': 'c', 'у': 'u',
        'ф': 'f', 'х': 'h', 'ц': 'c', 'ч': 'c', 'џ': 'dz', 'ш': 's',
    }
)  # fmt: skip
_WORD = re.compile(r'\w+')


def fold(text: str) -> str:
    """Lower case, Serbian Cyrillic in Latin, accents dropped, spaces collapsed."""
    text = (text or '').lower().translate(_CYRILLIC).replace('đ', 'dj')
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    return ' '.join(text.split())


def _parts(product) -> dict[str, list[str]]:
    """Everything is read from the primary: a refresh runs inside the save that
    wrote these rows, and a replica would not have them yet."""
    from django.db import DEFAULT_DB_ALIAS as DB  # noqa: PLC0415

    from core.hooks import MorpheusEvents, hook_registry  # noqa: PLC0415
    from core.text import plain_text  # noqa: PLC0415
    from plugins.installed.catalog.models import Category, ProductVariant  # noqa: PLC0415

    variants = list(
        ProductVariant.objects.using(DB).filter(product_id=product.pk).values_list('sku', 'name')
    )
    tags = list(product.tags.get_queryset().using(DB).values_list('name', flat=True))
    category = (
        Category.objects.using(DB)
        .filter(pk=product.category_id)
        .values_list('name', flat=True)
        .first()
        if product.category_id
        else ''
    )
    extra = hook_registry.filter(MorpheusEvents.PRODUCT_SEARCH_TEXT, [], product=product)
    return {
        'A': [product.name, product.sku, *(sku for sku, _n in variants)],
        'B': [
            plain_text(product.short_description or ''),
            *(extra if isinstance(extra, list) else []),
        ],
        'C': [
            plain_text(product.description or '')[:_DESCRIPTION_CHARS],
            *tags,
            category or '',
            *(name for _s, name in variants),
        ],
    }


def _joined(texts: Iterable) -> str:
    return fold(' '.join(str(t) for t in texts if t))


def refresh(product) -> None:
    """Rewrite one product's search words. Never raises: a failure is logged and
    rolled back to its own savepoint, so the caller's save stands."""
    from django.db import DEFAULT_DB_ALIAS  # noqa: PLC0415

    from plugins.installed.catalog.models import Product  # noqa: PLC0415

    try:
        with transaction.atomic():
            product = Product.objects.using(DEFAULT_DB_ALIAS).filter(pk=product.pk).first()
            if product is None:
                return
            parts = {weight: _joined(texts) for weight, texts in _parts(product).items()}
            values = {'search_text': ' '.join(t for t in parts.values() if t)}
            if connection.vendor == 'postgresql':
                from django.contrib.postgres.search import SearchVector  # noqa: PLC0415

                vector = None
                for weight, text in parts.items():
                    piece = SearchVector(Value(text), weight=weight, config='simple')
                    vector = piece if vector is None else vector + piece
                values['search_vector'] = vector
            Product.objects.filter(pk=product.pk).update(**values)
    except Exception:  # noqa: BLE001 — search words must never cost a save
        logger.exception('catalog.search: could not refresh product %s', product.pk)


def refresh_all(batch: int = 200) -> int:
    """Rewrite every product's search words; returns how many were done."""
    from plugins.installed.catalog.models import Product  # noqa: PLC0415

    done = 0
    qs = Product.objects.select_related('category').prefetch_related('tags').order_by('pk')
    for product in qs.iterator(chunk_size=batch):
        refresh(product)
        done += 1
    return done


def words(query: str) -> list[str]:
    return _WORD.findall(fold(query))[:MAX_WORDS]


def search(qs, query: str, *, also: Iterable = ()):
    """The products in ``qs`` the query finds, annotated with ``search_rank``.

    A product matches when every word starts a word of its text, when its SKU is the
    query, or when its id is in ``also`` (ids another engine found; they rank last).
    """
    raw = (query or '').strip()[:200]
    typed = words(raw)
    extra = list(dict.fromkeys(also))
    if not typed:
        match = Q(pk__in=[])
        rank = Value(0.0)
    elif connection.vendor == 'postgresql':
        from django.contrib.postgres.search import SearchQuery, SearchRank  # noqa: PLC0415

        tsquery = SearchQuery(
            ' & '.join(f'{w}:*' for w in typed), search_type='raw', config='simple'
        )
        match = Q(search_vector=tsquery)
        # ts_rank scores a row that holds only some of the words too, so a row
        # another engine added could outrank a real match: only a match is ranked.
        rank = Case(
            When(match, then=Value(1.0) + Coalesce(SearchRank(F('search_vector'), tsquery), 0.0)),
            default=Value(0.0),
            output_field=FloatField(),
        )
    else:
        match = Q()
        for word in typed:
            match &= Q(search_text__icontains=word)
        rank = Case(
            When(Q(name__icontains=raw) & match, then=Value(2.0)),
            When(match, then=Value(1.0)),
            default=Value(0.0),
            output_field=FloatField(),
        )
    found = match
    if raw:
        found |= Q(sku__iexact=raw)
    if extra:
        found |= Q(pk__in=extra)
    return qs.filter(found).annotate(search_rank=rank)
