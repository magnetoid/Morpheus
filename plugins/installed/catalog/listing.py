"""How a product list is narrowed and ordered: one rule for the shop's page and GraphQL (R11).

The shop's product list (storefront) and GraphQL's ``productsConnection`` both call
``narrow``. It applies, in order: the category and its active subcategories, a collection,
a tag, a price range, attribute values (``attr_<slug>=a,b``), then ``LISTING_FACETS`` (an app
that owns product data, such as the book app, narrows further and describes its filters), then
the sort. Search, pagination and how the filters are shown stay with each caller.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.utils.translation import gettext

from core.hooks import MorpheusEvents, hook_registry
from core.quote_only import prices_shown, without_by_quote

DEFAULT_SORT = 'for_you'

# key -> order_by arguments. 'for_you' is newest first, reordered later per visitor.
_SORTS = {
    'for_you': ('-created_at',),
    'newest': ('-created_at',),
    'oldest': ('created_at',),
    'price_asc': ('price',),
    'price_desc': ('-price',),
    'name': ('name',),
}


@dataclass
class Listing:
    queryset: object
    sort: str = DEFAULT_SORT
    # [(key, label)] in the order a shop shows them.
    sorts: list = field(default_factory=list)
    # [{'attr': Attribute, 'values': [AttributeValue], 'selected': set[str]}]
    attribute_facets: list = field(default_factory=list)
    selected_attributes: dict = field(default_factory=dict)
    # LISTING_FACETS' facets: [{'key','label','options':[{'value','label','count','selected'}], …}]
    facets: list = field(default_factory=list)
    chosen: dict = field(default_factory=dict)
    category: object = None
    tag_profile: object = None


def _values(params, key) -> list[str]:
    return [v for chunk in params.getlist(key) for v in str(chunk).split(',') if v]


def _ordered(qs, params, extra: list):
    """(``qs`` in the chosen order, the sort's key, the sorts a shop offers)."""
    sort_map = dict(_SORTS)
    for key, _label, order in extra:
        sort_map[key] = tuple(order)
    # A searched list (catalog.search.fulltext annotates the rank) is best match first
    # unless the shopper picks another order.
    searched = 'search_rank' in qs.query.annotations
    if searched:
        sort_map['relevance'] = ('-search_rank', '-created_at')
    sort = (params.get('sort') or ('relevance' if searched else DEFAULT_SORT)).strip()
    if sort not in sort_map:
        sort = DEFAULT_SORT
    # The id breaks ties (one price, one name): Postgres may return tied rows in a
    # different order for each LIMIT/OFFSET, so a next page could repeat or skip some.
    qs = qs.order_by(*sort_map[sort], 'pk')

    sorts = [('relevance', gettext('Best match'))] if searched else []
    sorts += [('newest', gettext('Newest')), ('name', gettext('Title A–Z'))]
    sorts += [(k, label) for k, label, _o in extra if k == 'author']
    sorts += [('price_asc', gettext('Price ↑')), ('price_desc', gettext('Price ↓'))]
    sorts += [(k, label) for k, label, _o in extra if k != 'author']
    return qs, sort, sorts


def narrow(qs, params) -> Listing:
    """``qs`` narrowed by ``params`` (a QueryDict) and ordered; see the module's docstring."""
    from plugins.installed.catalog.category_tree import in_categories  # noqa: PLC0415
    from plugins.installed.catalog.models import Category, TagProfile  # noqa: PLC0415

    category = None
    cat_slug = (params.get('category') or '').strip()
    if cat_slug:
        category = Category.objects.filter(slug=cat_slug, is_active=True).first()
        qs = qs.filter(in_categories([category]) if category else Q(pk__in=[])).distinct()

    col_slug = (params.get('collection') or '').strip()
    if col_slug:
        qs = qs.filter(collections__slug=col_slug)

    tag_profile = None
    tag_slug = (params.get('tag') or '').strip()
    if tag_slug:
        # Product cards link by the tag's slug while the tag is stored by name.
        qs = qs.filter(Q(tags__name__iexact=tag_slug) | Q(tags__slug__iexact=tag_slug))
        tag_profile = TagProfile.for_tag(tag_slug)

    try:
        low, high = (
            Decimal(params.get(key)) if params.get(key) else None
            for key in ('price_min', 'price_max')
        )
        if (low is not None or high is not None) and not prices_shown():
            # A price nobody is shown must not answer "is it under 5,000?".
            qs = without_by_quote(qs)
        if low is not None:
            qs = qs.filter(price__gte=low)
        if high is not None:
            qs = qs.filter(price__lte=high)
    except (InvalidOperation, TypeError):
        pass

    selected: dict[str, list[str]] = {}
    for key in params:
        if not key.startswith('attr_'):
            continue
        values = _values(params, key)
        if not values:
            continue
        slug = key[len('attr_') :]
        selected[slug] = values
        qs = qs.filter(
            Q(productattribute__attribute__slug=slug, productattribute__values__slug__in=values)
            | Q(
                variants__attribute_values__attribute__slug=slug,
                variants__attribute_values__slug__in=values,
            )
        )
    qs = qs.distinct()

    found = hook_registry.filter(
        MorpheusEvents.LISTING_FACETS,
        {'queryset': qs, 'facets': [], 'sorts': [], 'chosen': {}},
        params=params,
        surface='product_list',
    )
    if not isinstance(found, dict) or found.get('queryset') is None:
        found = {'queryset': qs, 'facets': [], 'sorts': [], 'chosen': {}}
    qs = found['queryset']

    qs, sort, sorts = _ordered(qs, params, [s for s in found.get('sorts') or [] if len(s) == 3])

    return Listing(
        queryset=qs,
        sort=sort,
        sorts=sorts,
        attribute_facets=attribute_facets(qs, selected),
        selected_attributes=selected,
        facets=found.get('facets') or [],
        chosen=found.get('chosen') or {},
        category=category,
        tag_profile=tag_profile,
    )


def attribute_facets(qs, selected: dict) -> list[dict]:
    """The values any listed product (or its variants) carries, per filterable attribute.

    Four queries however many attributes there are."""
    from plugins.installed.catalog.models import Attribute, AttributeValue  # noqa: PLC0415

    attributes = list(Attribute.objects.filter(is_filterable=True).order_by('sort_order', 'name'))
    if not attributes:
        return []
    ids = set(
        AttributeValue.objects.filter(
            attribute__in=attributes, productattribute__product__in=qs
        ).values_list('id', flat=True)
    ) | set(
        AttributeValue.objects.filter(
            attribute__in=attributes, productvariant__product__in=qs
        ).values_list('id', flat=True)
    )
    by_attribute: dict = {}
    for value in AttributeValue.objects.filter(id__in=ids).order_by('sort_order', 'name'):
        by_attribute.setdefault(value.attribute_id, []).append(value)
    return [
        {'attr': a, 'values': by_attribute[a.id], 'selected': set(selected.get(a.slug, []))}
        for a in attributes
        if by_attribute.get(a.id)
    ]
