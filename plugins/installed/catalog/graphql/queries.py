import base64

import strawberry
from django.db.models import Avg, Count, Prefetch, Q
from django.http import QueryDict

from api.graphql_permissions import current_channel_id
from plugins.installed.catalog.category_tree import in_categories
from plugins.installed.catalog.graphql.types import (
    CategoryType,
    CollectionType,
    ProductType,
)
from plugins.installed.catalog.models import Category, Collection, Product, ProductImage

_PRODUCT_RELATED = ('category', 'vendor')
_PRODUCT_PREFETCH = (
    'variants',
    Prefetch('images', queryset=ProductImage.objects.order_by('sort_order')),
    'tags',
    'collections',
)

_REVIEW_ANNOTATIONS = {
    '_avg_rating': Avg('reviews__rating', filter=Q(reviews__is_approved=True)),
    '_review_count': Count('reviews', filter=Q(reviews__is_approved=True), distinct=True),
}

_MAX_FIRST = 100
_MAX_SEARCH_LEN = 100


def _clamp_first(first: int) -> int:
    return max(1, min(first, _MAX_FIRST))


def _apply_fts(qs, term: str):
    """Postgres full-text search with relevance, LIKE fallback elsewhere."""
    from django.db import connection

    if connection.vendor == 'postgresql':
        try:
            from django.contrib.postgres.search import (
                SearchQuery,
                SearchRank,
                SearchVector,
            )

            vector = (
                SearchVector('name', weight='A')
                + SearchVector('short_description', weight='B')
                + SearchVector('description', weight='C')
            )
            search_q = SearchQuery(term, search_type='websearch')
            return (
                qs.annotate(_rank=SearchRank(vector, search_q))
                .filter(Q(_rank__gt=0) | Q(sku__iexact=term))
                .order_by('-_rank', '-created_at')
                .distinct()
            )
        except Exception:  # noqa: BLE001, S110
            pass
    return qs.filter(
        Q(name__icontains=term)
        | Q(short_description__icontains=term)
        | Q(tags__name__icontains=term)
        | Q(sku__iexact=term)
    ).distinct()


def _scope_to_channel(qs, info):
    channel_id = current_channel_id(info)
    if channel_id:
        qs = qs.filter(channels=channel_id)
    return qs


# --- productsConnection (R11): the catalogue a page at a time, with the shop's filters ---


@strawberry.input(
    description='Values chosen for one filter: an attribute as attr_<slug>, or a '
    "filter an app describes in `facets` (the book app's genre, author, …)."
)
class FacetChoiceInput:
    key: str
    values: list[str]


@strawberry.input(description="Narrows productsConnection as the shop's product list does.")
class ProductListingFilter:
    search: str | None = None
    category: str | None = strawberry.field(
        default=None, description='A category slug; its active subcategories are included.'
    )
    collection: str | None = None
    tag: str | None = None
    featured: bool | None = None
    price_min: str | None = None
    price_max: str | None = None
    choices: list[FacetChoiceInput] | None = None


@strawberry.type
class ListingFacetOption:
    value: str
    label: str
    count: int | None
    selected: bool


@strawberry.type
class ListingFacet:
    key: str
    label: str
    lazy: bool = strawberry.field(
        description='Only the chosen options are listed; ask with expandFacet for all of them.'
    )
    options: list[ListingFacetOption]


@strawberry.type
class ListingSort:
    key: str
    label: str


@strawberry.type
class CataloguePageInfo:
    has_next_page: bool
    has_previous_page: bool
    start_cursor: str | None
    end_cursor: str | None


@strawberry.type
class ProductEdge:
    cursor: str
    node: ProductType


@strawberry.type
class ProductConnection:
    edges: list[ProductEdge]
    nodes: list[ProductType]
    page_info: CataloguePageInfo
    total_count: int
    facets: list[ListingFacet]
    sorts: list[ListingSort]


def _cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(f'o:{offset}'.encode()).decode()


def _offset(cursor: str | None) -> int:
    """Where the page after ``cursor`` starts; an unreadable cursor starts at the beginning."""
    if not cursor:
        return 0
    try:
        kind, _sep, number = base64.urlsafe_b64decode(cursor.encode()).decode().partition(':')
        return int(number) + 1 if kind == 'o' and int(number) >= 0 else 0
    except (ValueError, UnicodeDecodeError):
        return 0


def _params(filter_: ProductListingFilter | None, sort: str | None) -> QueryDict:
    params = QueryDict(mutable=True)
    if filter_:
        for key, value in (
            ('category', filter_.category),
            ('collection', filter_.collection),
            ('tag', filter_.tag),
            ('price_min', filter_.price_min),
            ('price_max', filter_.price_max),
        ):
            if value:
                params[key] = value
        for choice in filter_.choices or []:
            params.setlist(choice.key, [v for v in choice.values if v])
    if sort:
        params['sort'] = sort
    return params


def _facets(found) -> list[ListingFacet]:
    out = [
        ListingFacet(
            key=f'attr_{f["attr"].slug}',
            label=f['attr'].name,
            lazy=False,
            options=[
                ListingFacetOption(
                    value=v.slug, label=v.name, count=None, selected=v.slug in f['selected']
                )
                for v in f['values']
            ],
        )
        for f in found.attribute_facets
    ]
    for f in found.facets:
        out.append(
            ListingFacet(
                key=str(f.get('key', '')),
                label=str(f.get('label', '')),
                lazy=bool(f.get('lazy')),
                options=[
                    ListingFacetOption(
                        value=str(o.get('value', '')),
                        label=str(o.get('label', '')),
                        count=o.get('count'),
                        selected=bool(o.get('selected')),
                    )
                    for o in f.get('options') or []
                ],
            )
        )
    return out


@strawberry.type
class CatalogQueryExtension:
    @strawberry.field(description='Get a single product by its slug')
    def product(self, info: strawberry.Info, slug: str) -> ProductType | None:
        qs = (
            # No product page for a service: a booking listing's product is booked on
            # its own page (/products/<slug>/ redirects there).
            Product.objects.shoppable()
            .filter(slug=slug)
            .select_related(*_PRODUCT_RELATED)
            .prefetch_related(*_PRODUCT_PREFETCH)
        )
        qs = _scope_to_channel(qs, info)
        return qs.first()

    @strawberry.field(description='Get a list of active products')
    def products(
        self,
        info: strawberry.Info,
        first: int = 50,
        featured: bool | None = None,
        search: str | None = None,
        category: str | None = None,
    ) -> list[ProductType]:
        first = _clamp_first(first)

        qs = (
            Product.objects.shoppable()
            .select_related(*_PRODUCT_RELATED)
            .prefetch_related(*_PRODUCT_PREFETCH)
            .annotate(**_REVIEW_ANNOTATIONS)
        )
        qs = _scope_to_channel(qs, info)

        if featured is not None:
            qs = qs.filter(is_featured=featured)
        if search:
            search = search.strip()[:_MAX_SEARCH_LEN]
            if search:
                qs = _apply_fts(qs, search)
        if category:
            # The category and its active subcategories (catalog/category_tree.py).
            roots = list(Category.objects.filter(slug=category, is_active=True))
            qs = qs.filter(in_categories(roots)).distinct() if roots else qs.none()

        return list(qs[:first])

    @strawberry.field(
        description="Active products a page at a time, narrowed and ordered as the shop's "
        'product list is, with the filters and sorts that list offers.'
    )
    def products_connection(
        self,
        info: strawberry.Info,
        first: int = 24,
        after: str | None = None,
        sort: str | None = None,
        filter: ProductListingFilter | None = None,  # noqa: A002
        expand_facet: str | None = None,
    ) -> ProductConnection:
        from plugins.installed.catalog.listing import narrow  # noqa: PLC0415

        first = _clamp_first(first)
        start = _offset(after)
        qs = (
            Product.objects.shoppable()
            .select_related(*_PRODUCT_RELATED)
            .prefetch_related(*_PRODUCT_PREFETCH)
            .annotate(**_REVIEW_ANNOTATIONS)
        )
        qs = _scope_to_channel(qs, info)
        if filter and filter.featured is not None:
            qs = qs.filter(is_featured=filter.featured)
        search = ((filter.search if filter else None) or '').strip()[:_MAX_SEARCH_LEN]
        if search:
            qs = _apply_fts(qs, search)
        params = _params(filter, sort)
        found = narrow(qs, params)
        facets = _facets(found)
        if expand_facet:
            # An app describes a long filter (the book app's author) by its chosen
            # options only, unless asked for that one: as the shop's panel asks.
            wide = params.copy()
            wide['facet_panel'] = expand_facet
            full = {f.key: f for f in _facets(narrow(qs, wide)) if f.key == expand_facet}
            facets = [full.get(f.key, f) for f in facets]

        total = found.queryset.count()
        rows = list(found.queryset[start : start + first])
        edges = [ProductEdge(cursor=_cursor(start + i), node=p) for i, p in enumerate(rows)]
        return ProductConnection(
            edges=edges,
            nodes=rows,
            page_info=CataloguePageInfo(
                has_next_page=start + len(rows) < total,
                has_previous_page=start > 0,
                start_cursor=edges[0].cursor if edges else None,
                end_cursor=edges[-1].cursor if edges else None,
            ),
            total_count=total,
            facets=facets,
            sorts=[ListingSort(key=k, label=str(label)) for k, label in found.sorts],
        )

    @strawberry.field(description='Get a list of active collections')
    def collections(
        self,
        info: strawberry.Info,
        first: int = 50,
        featured: bool | None = None,
    ) -> list[CollectionType]:
        first = _clamp_first(first)
        qs = Collection.objects.filter(is_active=True)
        if featured is not None:
            qs = qs.filter(is_featured=featured)
        return list(qs.order_by('sort_order', 'name')[:first])

    @strawberry.field(description='Get a list of all active categories')
    def categories(
        self,
        info: strawberry.Info,
        first: int = 50,
        top_level: bool | None = None,
    ) -> list[CategoryType]:
        first = _clamp_first(first)
        qs = Category.objects.filter(is_active=True).select_related('parent')
        if top_level:
            qs = qs.filter(parent__isnull=True)
        return list(qs[:first])
