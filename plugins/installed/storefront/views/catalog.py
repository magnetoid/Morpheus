"""Catalog browse + search surfaces: PLP, PDP, search, category landings,
author landings, staff picks, categories, JSON quick-search.

Also exports the PDP helpers (_pdp_faqs, _published_reviews, _book_specs,
_related_products) and the hybrid-search helpers (_apply_search,
_metafield_search_ids). They're consumed by other modules in this package.
"""

# ruff: noqa: PLC0415, PLR0912, PLR0915, S110, I001
# - PLC0415: inline imports across this file are intentional — every
#   view-level function imports only what it needs, keeping import time
#   low and avoiding circular deps with metafields / cms / ai_assistant.
# - PLR0912 / PLR0915: product_list / product_detail / author_detail are
#   the catalog's hot paths; splitting them prematurely would make the
#   request flow harder to read.
# - S110: defensive try/except/pass around optional integrations (videos,
#   metafields, similar-to) is deliberate — they must never break a PDP.
# - I001: per-function localised import groups intentionally.
from __future__ import annotations

import contextlib
import logging

from django.utils.translation import gettext

from api.client import internal_graphql
from morpheus.core import MorpheusEvents, hook_registry
from morpheus.app.views import render
from plugins.installed.storefront.breadcrumbs import category_crumbs, product_category_crumbs
from plugins.installed.storefront.services import catalogue_label, page_intro, store_name
from plugins.registry import app_registry

from ._queries import PRODUCT_DETAIL_QUERY

logger = logging.getLogger(__name__)


def _paginate(qs, per_page, request):
    """Page a listing, and 404 a page number that isn't there.

    Django's paginator clamps an out-of-range number back to page 1 — friendly
    for a person who typed a URL, expensive for a store. `?page=999` returned
    200 with page 1's products, under a canonical naming *itself*, so every
    integer was a separate indexable page claiming to be the original: an
    unbounded family of duplicates competing with the category they came from,
    and crawl budget spent on all of them.

    A page that does not exist gets the same answer as any other URL that does
    not exist. Page 1 of an empty listing is still a page (Django's
    `allow_empty_first_page`), so an empty category renders normally — and the
    SEO layer reads the paginator's count to keep it out of the index.
    """
    from core.utils.pagination import paginate_or_404  # noqa: PLC0415

    return paginate_or_404(qs, per_page, request)


def _surface_reorder(request, surface, products):
    """Merchandising takeover (STOREFRONT_PRODUCTS, reorder-only, fail-soft).

    Lets a dynamics surface block re-rank the current page slice; with no
    block (or dynamics disabled) the list passes through unchanged.
    """
    try:
        from morpheus.core import MorpheusEvents, hook_registry

        return (
            hook_registry.filter(
                MorpheusEvents.STOREFRONT_PRODUCTS,
                value=products,
                surface=surface,
                request=request,
                limit=len(products) or 1,
            )
            or products
        )
    except Exception:
        return products


def product_list(request):
    """Product list with merchant-friendly facets: category, tag, price range,
    attribute facets (size/color/brand/...), and sort."""
    from decimal import Decimal, InvalidOperation
    from django.db.models import Q
    from plugins.installed.catalog.models import (
        Attribute,
        AttributeValue,
        Category,
        Product,
    )

    # prefetch_related('images') feeds the cache-friendly primary_image property
    # so each product card resolves its cover from memory, not a per-row query
    # (the PLP N+1 the audit flagged); 'variants' does the same for a variable
    # product's card price (display_price, price_starts_from).
    qs = (
        Product.objects.shoppable()
        .select_related('category')
        .prefetch_related('images', 'variants')
    )

    # Search — Postgres full-text on Postgres backends, LIKE fallback elsewhere.
    q = (request.GET.get('q') or '').strip()
    if q:
        qs = _apply_search(qs, q)

    # Category filter — the category and its active subcategories, by primary
    # category or cross-listing (catalog/category_tree.py), as category_detail lists.
    cat_slug = (request.GET.get('category') or '').strip()
    if cat_slug:
        from plugins.installed.catalog.category_tree import in_categories  # noqa: PLC0415

        cat = Category.objects.filter(slug=cat_slug, is_active=True).first()
        qs = qs.filter(in_categories([cat]) if cat else Q(pk__in=[])).distinct()

    # Collection filter — `?collection=<slug>` (curated merchandising sets;
    # the PDP "Featured in" chips link here so a shopper can browse the set).
    col_slug = (request.GET.get('collection') or '').strip()
    if col_slug:
        qs = qs.filter(collections__slug=col_slug)

    # Tag filter
    tag_slug = (request.GET.get('tag') or '').strip()
    selected_tag_obj = None
    if tag_slug:
        # Match by slug OR name — product cards link by tag.slug while the tag
        # itself is stored by name, so a name-only filter missed slugged links.
        from django.db.models import Q  # noqa: PLC0415

        qs = qs.filter(Q(tags__name__iexact=tag_slug) | Q(tags__slug__iexact=tag_slug))
        # Editorial copy for the tag landing (title + description below it).
        from plugins.installed.catalog.models import TagProfile  # noqa: PLC0415

        selected_tag_obj = TagProfile.for_tag(tag_slug)

    # Book filters — `?author=Hanna Rieder`, `?publisher=Pelican Press`.
    # Model-first (BookProduct) with a legacy book.* metafield fallback.
    book_filter = {}
    for qk in ('publisher',):
        v = (request.GET.get(qk) or '').strip()
        if v:
            book_filter[qk] = v
    for qk, v in book_filter.items():
        try:
            if app_registry.is_active('book_product'):
                from plugins.installed.book_product.compat import product_ids_for

                qs = qs.filter(id__in=product_ids_for(qk, v))
        except Exception:  # noqa: BLE001
            pass

    # Price range
    pmin = request.GET.get('price_min')
    pmax = request.GET.get('price_max')
    try:
        if pmin:
            qs = qs.filter(price__gte=Decimal(pmin))
        if pmax:
            qs = qs.filter(price__lte=Decimal(pmax))
    except (InvalidOperation, TypeError):
        pass

    # Attribute facets — `?attr_<slug>=value1,value2`.
    selected_attrs: dict[str, list[str]] = {}
    for key, raw in request.GET.lists():
        if not key.startswith('attr_'):
            continue
        attr_slug = key[len('attr_') :]
        values = [
            v for chunk in raw for v in (chunk.split(',') if isinstance(chunk, str) else []) if v
        ]
        if not values:
            continue
        selected_attrs[attr_slug] = values
        q_obj = Q(
            productattribute__attribute__slug=attr_slug, productattribute__values__slug__in=values
        ) | Q(
            variants__attribute_values__attribute__slug=attr_slug,
            variants__attribute_values__slug__in=values,
        )
        qs = qs.filter(q_obj)

    qs = qs.distinct()

    # Filters other apps own (the book app: genre, topic, author, format, length).
    listing = hook_registry.filter(
        MorpheusEvents.LISTING_FACETS,
        {'queryset': qs, 'facets': [], 'sorts': [], 'chosen': {}},
        params=request.GET,
        surface='product_list',
    )
    if not isinstance(listing, dict) or listing.get('queryset') is None:
        listing = {'queryset': qs, 'facets': [], 'sorts': [], 'chosen': {}}
    qs = listing['queryset']
    listing_facets = listing.get('facets') or []
    chosen_facets = listing.get('chosen') or {}

    # A long filter panel (a facet the owning app marks `lazy`) arrives with its chosen
    # options only and fetches the whole list when opened: the same listing, with
    # `facet_panel` naming it, answers with that panel's options as JSON (not an HTML
    # page, so analytics counts no pageview).
    panel_key = (request.GET.get('facet_panel') or '').strip()
    if panel_key:
        from django.http import Http404, JsonResponse  # noqa: PLC0415
        from django.template.loader import render_to_string  # noqa: PLC0415

        panel = next(
            (f for f in listing_facets if f.get('key') == panel_key and not f.get('lazy')), None
        )
        if panel is None:
            raise Http404('No such filter panel')
        html = render_to_string('storefront/_listing_facet_options.html', {'facet': panel})
        return JsonResponse({'html': html})
    _panel_qs = request.GET.copy()
    # Page and order never change a panel's list: without them more requests share an
    # edge-cached answer.
    _panel_qs.pop('page', None)
    _panel_qs.pop('sort', None)
    for facet in listing_facets:
        if facet.get('lazy'):
            _panel_qs['facet_panel'] = facet['key']
            facet['options_url'] = f'{request.path}?{_panel_qs.urlencode()}'

    # Sort
    sort = (request.GET.get('sort') or 'for_you').strip()
    sort_map = {
        'for_you': ('-created_at',),  # Base sort, dynamically reordered later
        'newest': ('-created_at',),
        'oldest': ('created_at',),
        'price_asc': ('price',),
        'price_desc': ('-price',),
        'name': ('name',),
    }
    extra_sorts = [s for s in listing.get('sorts') or [] if len(s) == 3]
    for key, _label, order in extra_sorts:
        sort_map[key] = tuple(order)
    qs = qs.order_by(*sort_map.get(sort, ('-created_at',)))
    listing_sorts = [('newest', gettext('Newest')), ('name', gettext('Title A–Z'))]
    listing_sorts += [(k, label) for k, label, _o in extra_sorts if k == 'author']
    listing_sorts += [('price_asc', gettext('Price ↑')), ('price_desc', gettext('Price ↓'))]
    listing_sorts += [(k, label) for k, label, _o in extra_sorts if k != 'author']

    # Build facet panel: the values any listed product (or its variants) carries, for
    # every filterable attribute at once — four queries however many filters there are
    # (it was three per attribute, two of them embedding the whole product query).
    facet_attributes = list(
        Attribute.objects.filter(is_filterable=True).order_by('sort_order', 'name')
    )
    facets = []
    if facet_attributes:
        value_ids = set(
            AttributeValue.objects.filter(
                attribute__in=facet_attributes, productattribute__product__in=qs
            ).values_list('id', flat=True)
        ) | set(
            AttributeValue.objects.filter(
                attribute__in=facet_attributes, productvariant__product__in=qs
            ).values_list('id', flat=True)
        )
        values_by_attr: dict = {}
        for value in AttributeValue.objects.filter(id__in=value_ids).order_by('sort_order', 'name'):
            values_by_attr.setdefault(value.attribute_id, []).append(value)
        for attr in facet_attributes:
            if values_by_attr.get(attr.id):
                facets.append(
                    {
                        'attr': attr,
                        'values': values_by_attr[attr.id],
                        'selected': set(selected_attrs.get(attr.slug, [])),
                    }
                )

    # Pagination — 60 per page. ?page=N navigates; a number past the end 404s
    # rather than silently serving page 1 under its own canonical.
    page_obj = _paginate(qs, 60, request)
    paginator = page_obj.paginator
    products = list(page_obj.object_list)

    if q and page_obj.number == 1:
        # Server-side SEARCH_PERFORMED truth (ad-blocker-proof) — the header
        # quick-search posts here, so this is the authoritative count site. The
        # total (not the page slice) is what the zero_search collector reads as
        # `result_count`; 0 → the analyzer proposes a synonym mapping. The next
        # page of results is the same search, so it fires on the first only.
        with contextlib.suppress(Exception):
            hook_registry.fire(
                MorpheusEvents.SEARCH_PERFORMED,
                query=q,
                result_count=paginator.count,
                request=request,
            )

    # Advanced Personalization: Reorder the page dynamically if 'for_you' intent sort is active
    if sort == 'for_you':
        products = hook_registry.filter(
            MorpheusEvents.PRODUCT_LIST_REORDER,
            value=products,
            request=request,
            surface='catalog_plp',
        )
        products = _surface_reorder(request, 'plp_default', products)

    # Query-string base for pagination links — drops `page` so the template
    # can append it cleanly while preserving every active filter (search,
    # category, collection, tag, author, sort, attribute facets, …).
    _qs_no_page = request.GET.copy()
    _qs_no_page.pop('page', None)
    paginator_base_qs = _qs_no_page.urlencode()

    # Every active category, each top level followed by its subcategories (`depth`).
    from plugins.installed.catalog.category_tree import display_tree  # noqa: PLC0415

    categories_list = display_tree()

    selected_cat = next((c for c in categories_list if c.slug == cat_slug), None)

    # SEO title/name for the listing. This drives the <title> (via seo_title →
    # {% storefront_head %}), the CollectionPage JSON-LD name, and the OG title — the
    # theme's {% block title %} is NOT what renders <title> (base.html emits it
    # through the head), so this must mirror that block's precedence or filtered
    # PLPs all title as the catalogue label. Order: author > publisher > category > tag
    # > search > default.
    def _single(key):
        """The one chosen value of `key` when it is the only book facet chosen."""
        values = chosen_facets.get(key) or []
        others = [k for k, v in chosen_facets.items() if v and k != key]
        if len(values) != 1 or others:
            return ''
        facet = next((f for f in listing_facets if f['key'] == key), None)
        option = next((o for o in (facet or {}).get('options', []) if o['selected']), None)
        return option['label'] if option else values[0]

    selected_author = _single('author')
    selected_genre_label = _single('genre')

    def _without(key, value):
        # Compare as the filters read them (trimmed, any case): a lower-case author
        # link or a phone search with a trailing space must still be removable.
        def norm(v):
            return (v or '').strip().casefold()

        q = request.GET.copy()
        q.pop('page', None)
        q.setlist(key, [v for v in q.getlist(key) if norm(v) != norm(value)])
        encoded = q.urlencode()
        return f'?{encoded}' if encoded else '/products/'

    # Every active filter as a removable chip; removing one keeps all the others.
    filter_chips = []
    for key, label, value, shown in (
        ('q', gettext('Search'), q, q),
        (
            'publisher',
            gettext('Publisher'),
            book_filter.get('publisher', ''),
            book_filter.get('publisher', ''),
        ),
        (
            'category',
            gettext('Category'),
            cat_slug,
            selected_cat.name if selected_cat else cat_slug,
        ),
        (
            'tag',
            gettext('Tag'),
            tag_slug,
            (selected_tag_obj.name if selected_tag_obj else '') or tag_slug,
        ),
    ):
        if value:
            filter_chips.append({'label': f'{label}: {shown}', 'href': _without(key, value)})
    facet_chips = [
        {'label': f'{f["label"]}: {o["label"]}', 'href': _without(f['key'], o['value'])}
        for f in listing_facets
        for o in f['options']
        if o['selected']
    ]
    filter_chips += facet_chips
    chosen_count = len(facet_chips)

    _author_label = selected_author
    _publisher_label = book_filter.get('publisher', '')
    _tag_label = (selected_tag_obj.name if selected_tag_obj else '') or tag_slug
    if _author_label:
        plp_name = f'Books by {_author_label}'
    elif _publisher_label:
        plp_name = f'{_publisher_label} titles'
    elif selected_genre_label:
        plp_name = selected_genre_label
    elif selected_cat:
        plp_name = selected_cat.name
    elif _tag_label:
        plp_name = _tag_label
    elif q:
        plp_name = gettext('Search: %(q)s') % {'q': q}
    else:
        plp_name = catalogue_label()
    plp_items = [
        {
            'name': p.name,
            'url': request.build_absolute_uri(f'/products/{p.slug}/'),
            'image': (
                p.primary_image.image.url
                if p.primary_image and getattr(p.primary_image, 'image', None)
                else ''
            ),
        }
        for p in products[:50]
    ]
    breadcrumb_items = [
        {'name': gettext('Home'), 'url': request.build_absolute_uri('/')},
        {'name': catalogue_label(), 'url': request.build_absolute_uri('/products/')},
    ]
    if selected_cat:
        # The category's own page and its parents, as on a product page.
        breadcrumb_items.extend(product_category_crumbs(request, category=selected_cat))
    # Only the unfiltered shelf uses the page-level intro — a filtered view is
    # introduced by its own Category/Tag/author copy just below the h1, and a
    # sitewide "everything we shelve" lede under a genre's results is simply
    # wrong (it also leaked into that variant's meta description). EVERY filter
    # this view accepts has to be listed here, not just the ones with their own
    # lede: genre/topic/collection are the primary browse axes.
    _is_filtered = bool(
        q
        or cat_slug
        or chosen_facets
        or col_slug
        or tag_slug
        or book_filter
        or pmin
        or pmax
        or selected_attrs
    )
    _intro = (
        {'body': '', 'meta_description': ''} if _is_filtered else page_intro(request, 'products')
    )
    return render(
        request,
        'storefront/product_list.html',
        {
            'products': products,
            'categories': categories_list,
            'facets': facets,
            'search_query': q,
            'selected_category': cat_slug,
            'selected_category_obj': selected_cat,
            'selected_tag': tag_slug,
            'selected_tag_obj': selected_tag_obj,
            'selected_author': selected_author,
            'selected_genre_label': selected_genre_label,
            'listing_facets': listing_facets,
            'listing_sorts': listing_sorts,
            'filter_chips': filter_chips,
            'chosen_count': chosen_count,
            'result_count': paginator.count,
            'selected_publisher': book_filter.get('publisher', ''),
            'selected_sort': sort,
            'price_min': pmin or '',
            'price_max': pmax or '',
            'plp_items': plp_items,
            'plp_name': plp_name,
            'page_obj': page_obj,
            'paginator': paginator,
            'paginator_base_qs': paginator_base_qs,
            'breadcrumb_items': breadcrumb_items,
            # Unfiltered /products/ has no model of its own — its intro comes
            # from the STOREFRONT_PAGE_INTRO filter. The filtered variants
            # already have one (a Category/Tag/BookTaxonomyTerm row).
            'page_intro': _intro['body'],
            'seo_title': f'{plp_name}',
            'seo_description': (
                (selected_cat.description if selected_cat and selected_cat.description else '')
                or (
                    selected_tag_obj.meta_description or selected_tag_obj.description
                    if selected_tag_obj
                    else ''
                )
                or _intro['meta_description']
                or _intro['body']
                or f'Browse everything {store_name()} sells.'
            )[:160],
        },
    )


def _apply_search(qs, q: str):
    """Three-tier retrieval:

    1. Typesense (sprint #3) — typo-tolerant + synonym-aware. Active
       when settings.TYPESENSE['host'] is set; falls through otherwise.
    2. Hybrid (BM25 + dense embeddings, RRF-fused) — the previous default,
       still used when Typesense is off or empty.
    3. SKU exact / metafield substring — backstop.
    """
    from django.db.models import Case, IntegerField, Q, When  # noqa: PLC0415
    from morpheus.core import MorpheusEvents, hook_registry  # noqa: PLC0415
    from plugins.installed.catalog.search import (  # noqa: PLC0415
        get_backend as _search_backend,
        search as _catalog_search,
    )

    typesense_ids: list = []
    if _search_backend() == 'typesense':
        try:
            result = _catalog_search(q, per_page=80)
            typesense_ids = list(result.product_ids)
        except Exception:  # noqa: BLE001 — fall through to hybrid on any error
            typesense_ids = []

    metafield_ids = list(_metafield_search_ids(q))
    # Hybrid ranking is contributed by ai_assistant via SEARCH_RANKED_IDS —
    # disabled/absent, the filter returns [] and tier 3 takes over.
    hybrid_ids = (
        list(hook_registry.filter(MorpheusEvents.SEARCH_RANKED_IDS, [], query=q, limit=80))
        if not typesense_ids
        else []
    )

    # Preserve Typesense ordering first, then hybrid, then metafield matches.
    union_ids = list(dict.fromkeys(typesense_ids + hybrid_ids + metafield_ids))
    if not union_ids:
        return qs.filter(Q(sku__iexact=q))

    filtered = qs.filter(Q(id__in=union_ids) | Q(sku__iexact=q))
    ranked_ids = typesense_ids or hybrid_ids
    if not ranked_ids:
        return filtered.order_by('-created_at')

    rank_cases = [When(pk=pid, then=idx) for idx, pid in enumerate(ranked_ids)]
    return filtered.annotate(
        _hybrid_rank=Case(
            *rank_cases,
            default=len(ranked_ids) + 1,
            output_field=IntegerField(),
        )
    ).order_by('_hybrid_rank', '-created_at')


def _metafield_search_ids(q: str) -> list:
    """Return product IDs whose book.author/publisher/isbn metafield contains q."""
    if not app_registry.is_active('metafields'):
        return []
    try:
        from django.contrib.contenttypes.models import ContentType
        from plugins.installed.catalog.models import Product
        from plugins.installed.metafields.models import Metafield

        ct = ContentType.objects.get_for_model(Product)
        return list(
            Metafield.objects.filter(
                content_type=ct,
                namespace='book',
                key__in=('author', 'publisher', 'isbn'),
                value__icontains=q,
            ).values_list('object_id', flat=True)
        )
    except Exception:  # noqa: BLE001
        return []


def _without_prices_if_by_quote(product: dict) -> bool:
    """A product sold by quote (core/quote_only.py) shows no price: the page's dict loses
    its prices, so no theme can print one. Returns whether it is sold by quote."""
    from core.quote_only import by_quote

    if not by_quote(product):
        return False
    for row in [product, *(product.get('variants') or [])]:
        for key in ('price', 'displayPrice', 'display_price', 'compareAtPrice'):
            if key in row:
                row[key] = None
        for key in ('isOnSale', 'priceStartsFrom', 'isFree'):
            if key in row:
                row[key] = False
    return True


def product_detail(request, slug):
    data = internal_graphql(PRODUCT_DETAIL_QUERY, variables={'slug': slug}, request=request)
    product = (data or {}).get('product')
    if not product:
        from morpheus.app.views import Http404

        raise Http404

    # Variant blurbs render as plain text on the PDP (pdp-variant__desc +
    # the data-variant-desc JS attr), but shortDescription is a rich-text
    # HTML field — flatten it so literal <p> tags don't leak. The product
    # lede keeps its HTML (rendered |safe).
    import html as _html
    import re as _re

    from django.utils.html import strip_tags as _strip_tags

    def _plain(s):
        return _re.sub(r'\s+', ' ', _html.unescape(_strip_tags(str(s or '')))).strip()

    for _v in product.get('variants') or []:
        if _v.get('shortDescription'):
            _v['shortDescription'] = _plain(_v['shortDescription'])

    from plugins.installed.catalog.models import Product as _Product

    try:
        product_row = (
            _Product.objects.filter(slug=slug)
            .select_related('vendor')
            .only(
                'id',
                'slug',
                'updated_at',
                # PRODUCT_VIEWED hands this row to subscribers as the product;
                # tracking's view_item reads these (a deferred price raises).
                'name',
                'sku',
                'product_type',
                'price',
                'price_currency',
                'category',
                'vendor__id',
                'vendor__name',
                'vendor__slug',
                'vendor__is_active',
            )
            .first()
        )
    except Exception:  # noqa: BLE001
        product_row = None

    pdp_vendor = None
    if product_row is not None and product_row.vendor and product_row.vendor.is_active:
        pdp_vendor = product_row.vendor

    # Server-side analytics: the funnel's product.viewed truth. Client
    # beacons are ad-blockable; this is not. Fail-soft — never break a PDP.
    try:
        from morpheus.core import MorpheusEvents, hook_registry  # noqa: PLC0415

        if product_row is not None:
            hook_registry.fire(
                MorpheusEvents.PRODUCT_VIEWED,
                product=product_row,
                customer=request.user if request.user.is_authenticated else None,
                request=request,
            )
    except Exception:  # noqa: BLE001, S110
        pass

    # In the page's language (core.i18n): the row the head reads, and a copy of the
    # GraphQL dict the template reads. After PRODUCT_VIEWED, whose subscribers report
    # the product's own name.
    if product_row is not None:
        from core.i18n.services import overlay_translation

        overlay_translation(product_row)
        shown = product_row.__dict__.get('_morph_untranslated') or {}
        keys = {
            'name': 'name',
            'short_description': 'shortDescription',
            'description': 'description',
        }
        product = {
            **product,
            **{key: getattr(product_row, field) for field, key in keys.items() if field in shown},
        }

    related = _related_products(slug, request=request)
    images = product.get('images') or []
    primary_images = sorted(
        (i for i in images if i.get('isPrimary')),
        key=lambda i: i.get('sortOrder') or 0,
    )[:2]
    primary_image = primary_images[0] if primary_images else None
    hero_image = primary_image or (images[0] if images else None)
    # One list for the visible trail and the BreadcrumbList: the category crumb is
    # the category's own page (or the page an app answers with, a book's genre),
    # never the `/products/?category=` filter address, which canonicalises to
    # /products/ (storefront/breadcrumbs.py).
    breadcrumb_items = [
        {'name': gettext('Home'), 'url': request.build_absolute_uri('/')},
        {'name': catalogue_label(), 'url': request.build_absolute_uri('/products/')},
        *product_category_crumbs(
            request,
            product=product_row if product_row is not None else product,
            category=_pdp_category(product_row, product),
        ),
        {'name': product.get('name') or slug, 'url': request.build_absolute_uri(request.path)},
    ]
    last_reviewed = None
    if product_row is not None:
        last_reviewed = product_row.updated_at
        if isinstance(product, dict):
            product['updatedAt'] = last_reviewed.isoformat()
    active_pdp_edit_url = ''
    pid = (product or {}).get('id') if isinstance(product, dict) else None
    if pid and request.user.is_authenticated and request.user.is_staff:
        active_pdp_edit_url = f'/dashboard/products/{pid}/'

    videos: list = []
    try:
        if app_registry.is_active('product_videos'):
            from plugins.installed.product_videos.models import ProductVideo

            videos = list(
                ProductVideo.objects.filter(product__slug=slug, is_active=True).order_by(
                    'sort_order', 'created_at'
                )[:15]
            )
    except Exception:  # noqa: BLE001
        pass

    review_summary = None
    if product_row is not None:
        try:
            cnt = product_row.review_count
            if cnt:
                avg = product_row.average_rating or 0
                review_summary = {
                    'count': cnt,
                    'avg': round(avg, 1),
                    'avg_int': int(avg),
                    'has_half': (avg - int(avg)) >= 0.5,
                }
        except Exception:  # noqa: BLE001
            pass

    # SEO meta — pass the Product instance as seo_object so SeoMeta
    # overrides + native model SEO fields + Product JSON-LD all light up.
    # Falls back to the GraphQL dict on the off-chance the row lookup
    # failed (resolve_meta is dict-safe).
    pdp_seo_obj = product_row if product_row is not None else product
    pdp_seo_image = ''
    if primary_image and primary_image.get('url'):
        pdp_seo_image = primary_image['url']
    elif hero_image and hero_image.get('url'):
        pdp_seo_image = hero_image['url']
    pdp_seo_description = _plain(
        product.get('shortDescription') or product.get('description') or ''
    )[:160]

    # Stock gate for the "Notify me when back in stock" form on the PDP.
    # Goes through the same shared availability vocabulary the cart, the
    # Open Graph tags and the JSON-LD offer already read (plugins.feed_mapping
    # → inventory.product_availability), so a product without variants or a
    # variant with no stock rows reads as untracked/purchasable (not empty),
    # a backorder variant stays buyable, and reservations count against
    # what's on hand — instead of a second, disagreeing query here.
    out_of_stock = False
    if product_row is not None and getattr(product_row, 'track_inventory', False):
        try:
            from plugins.feed_mapping import availability_to_schema  # noqa: PLC0415

            out_of_stock = availability_to_schema(product_row) == 'https://schema.org/OutOfStock'
        except Exception:  # noqa: BLE001
            out_of_stock = False

    product_codes = _product_codes(product_row)
    reviews_list = _published_reviews(slug, product_row=product_row)
    # Before anything copies a price out of the page's dict (the book's own offer).
    sold_by_quote = _without_prices_if_by_quote(product)
    book_jsonld_data = _book_jsonld_data(product_row, product, product_codes, out_of_stock)
    product_seo_extra = _product_seo_extra(
        product_row, primary_image, hero_image, review_summary, reviews_list
    )
    video_seo = _video_seo_data(videos, product)

    return render(
        request,
        'storefront/product_detail.html',
        {
            'product': product,
            'sold_by_quote': sold_by_quote,
            'book_jsonld_data': book_jsonld_data,
            'product_seo_extra': product_seo_extra,
            'video_seo': video_seo,
            'pdp_vendor': pdp_vendor,
            'review_summary': review_summary,
            'images': images,
            'hero_image': hero_image,
            'primary_image': primary_image,
            'primary_images': primary_images,
            'videos': videos,
            'related_products': related,
            'book_specs': _book_specs(slug),
            'product_codes': product_codes,
            'reviews': reviews_list,
            # In the cache key of the page's reviews: a reply, an edit or a review
            # hidden by staff shows at once instead of ten minutes later.
            'reviews_stamp': ','.join(str(r['updated_at'].timestamp()) for r in reviews_list),
            'pdp_faqs': _pdp_faqs(slug, product_row=product_row),
            'breadcrumb_items': breadcrumb_items,
            'last_reviewed': last_reviewed,
            'active_pdp_edit_url': active_pdp_edit_url,
            'out_of_stock': out_of_stock,
            'seo_object': pdp_seo_obj,
            'seo_title': product.get('name') or '',
            'seo_description': pdp_seo_description,
            'seo_image': pdp_seo_image,
            'seo_og_type': 'product',
        },
    )


def _pdp_category(product_row, product):
    """The product page's primary category row, or None."""
    from plugins.installed.catalog.models import Category  # noqa: PLC0415

    try:
        if product_row is not None:
            return product_row.category if product_row.category_id else None
        slug = ((product or {}).get('category') or {}).get('slug')
        return Category.objects.filter(slug=slug).first() if slug else None
    except Exception:  # noqa: BLE001 — a trail without its category beats a broken page
        return None


def _pdp_faqs(slug: str, *, product_row=None) -> list[dict]:
    """Return ``[{q, a}, ...]`` from the seo.pdp_faqs metafield, or []."""
    try:
        from plugins.installed.catalog.models import Product
        from plugins.installed.metafields.models import Metafield
    except Exception:  # noqa: BLE001
        return []
    try:
        product = product_row or Product.objects.filter(slug=slug).first()
        if product is None or not app_registry.is_active('metafields'):
            return []
        from django.contrib.contenttypes.models import ContentType

        ct = ContentType.objects.get_for_model(Product)
        mf = Metafield.objects.filter(
            content_type=ct,
            object_id=str(product.pk),
            namespace='seo',
            key='pdp_faqs',
        ).first()
    except Exception:  # noqa: BLE001
        return []
    if mf is None or not mf.value:
        return []
    import json as _json

    try:
        data = _json.loads(mf.value)
    except (ValueError, TypeError):
        return []
    out = []
    if isinstance(data, list):
        for item in data:
            if not isinstance(item, dict):
                continue
            q = (item.get('q') or '').strip()
            a = (item.get('a') or '').strip()
            if q and a:
                out.append({'q': q, 'a': a})
    return out


def _published_reviews(slug: str, limit: int = 4, *, product_row=None) -> list[dict]:
    """Return ``[{stars, body, author_name, created_at}, ...]`` for the PDP."""
    try:
        from plugins.installed.catalog.models import Product, Review
    except Exception:  # noqa: BLE001
        return []
    try:
        product = product_row or Product.objects.filter(slug=slug).first()
        if product is None:
            return []
        rows = (
            Review.objects.filter(product=product, is_approved=True)
            .select_related('customer')
            .order_by('-created_at')[:limit]
        )
    except Exception:  # noqa: BLE001
        return []
    replies = app_registry.is_active('reviews')
    out = []
    for r in rows:
        full_name = ''
        if r.customer is not None:
            full_name = (r.customer.get_full_name() or r.customer.email.split('@')[0]).strip()
        out.append(
            {
                'stars': '★' * r.rating + '☆' * (5 - r.rating),
                'body': r.body,
                'author_name': full_name or 'A reader',
                'created_at': r.created_at,
                'updated_at': r.updated_at,
                # Replying is the reviews app's; the review itself is the catalog's.
                'reply': r.merchant_reply if replies else '',
            }
        )
    return out


# Book-specific metafields rendered as a clean Specifications card on the PDP.
_BOOK_SPEC_FIELDS = (
    ('author', 'Author', 'author'),
    ('publisher', 'Publisher', 'publisher'),
    ('published_year', 'Year', ''),
    ('format', 'Format', ''),
    ('pages', 'Pages', ''),
    ('language', 'Language', ''),
)


def _product_codes(product_row) -> list[dict]:
    """Product identifier codes (ISBN/EAN/GTIN/UPC/MPN/ASIN) for the PDP."""
    if not app_registry.is_active('metafields'):
        return []
    try:
        from plugins.installed.metafields.identifiers import product_identifiers

        return product_identifiers(product_row)
    except Exception:  # noqa: BLE001
        return []


def _product_seo_extra(product_row, primary_image, hero_image, review_summary, reviews):
    """SAFE-assembled Product JSON-LD enrichments (image / aggregateRating /
    review) for the dict path; the brand comes from catalog's one source. Reads aggregates + relations + the
    GraphQL image dict only — never the product's deferred price field.
    """
    extra: dict = {}
    img = primary_image or hero_image or {}
    if isinstance(img, dict) and img.get('url'):
        extra['image'] = img['url']
    if review_summary and review_summary.get('count'):
        extra['aggregate_rating'] = {
            'value': review_summary.get('avg'),
            'count': review_summary['count'],
        }
        extra['reviews'] = [
            {
                'rating': r.get('stars'),
                'author': r.get('author_name'),
                'body': r.get('body'),
                'date': r.get('created_at'),
            }
            for r in (reviews or [])[:5]
            if r.get('stars')
        ]
    return extra or None


def _video_seo_data(videos, product):
    """Plain dicts for VideoObject JSON-LD from ProductVideo rows. Needs a
    poster (Google requires a thumbnail); description falls back to the title
    or product name so the required field is never empty."""
    fallback_name = (product.get('name') if isinstance(product, dict) else '') or 'Video'
    out = []
    for v in videos or []:
        poster = getattr(v, 'poster_url', '') or ''
        if not poster:
            continue
        title = (getattr(v, 'title', '') or '').strip()
        out.append(
            {
                'name': title or fallback_name,
                'description': title or fallback_name,
                'thumbnail_url': poster,
                'upload_date': getattr(v, 'created_at', None),
                'content_url': getattr(v, 'url', '') or '',
            }
        )
    return out


def _book_jsonld_data(product_row, product, product_codes, out_of_stock):
    """Assemble the plain dict for the graph's Book node (``book_jsonld_data``) from SAFE sources.

    Book attributes + identifiers come from relation queries keyed on the
    product PK (never the product's *deferred* Money/price field, which would
    KeyError); price comes from the GraphQL ``product`` dict. Returns None when
    there's no author — a Book Work needs a title + author to be valid.
    """
    if product_row is None or not isinstance(product, dict):
        return None
    if not app_registry.is_active('book_product'):
        return None
    try:
        from plugins.installed.book_product.compat import book_attrs

        ba = book_attrs(product_row)
    except Exception:  # noqa: BLE001
        return None
    author = str(ba.get('author') or '').strip()
    if not author:
        return None
    codes = {c.get('key'): c.get('value') for c in (product_codes or [])}
    price = product.get('price') if isinstance(product.get('price'), dict) else {}
    # Reconciliation identifiers for public-domain works (no own ISBN): the
    # Open Library work id → sameAs, and the OCLC number → edition identifier.
    # Both live in the 'book' metafield namespace (surfaced by book_attrs).
    olid = str(ba.get('openlibrary') or '').strip()
    same_as = []
    if olid:
        same_as.append(f'https://openlibrary.org/works/{olid}' if olid.startswith('OL') else olid)
    return {
        'name': product.get('name') or '',
        'path': f'/products/{product.get("slug") or product_row.slug}/',
        'authors': [a.strip() for a in author.replace(';', ',').split(',') if a.strip()],
        'isbn13': codes.get('isbn13'),
        'isbn10': codes.get('isbn10'),
        'oclc': ba.get('oclc'),
        'same_as': same_as,
        'book_format': ba.get('format'),
        'language': ba.get('language'),
        'date_published': ba.get('published_year'),
        'edition': ba.get('edition'),
        'price': price.get('amount'),
        'currency': price.get('currency') or 'USD',
        **_sale_rule_data(product_row.pk),
    }


def _sale_rule_data(product_id) -> dict:
    """Where the book may be sold, for its offer's regions (core/sale_countries.py)."""
    from core.sale_countries import rule_for  # noqa: PLC0415

    rule = rule_for(product_id)
    if rule is None:
        return {}
    return {'sale_rule': rule.rule, 'sale_countries': sorted(rule.countries)}


def _book_specs(slug: str) -> list[dict]:
    """Book attributes for the PDP ``[{label, value, link?}, ...]``.

    Reads the BookProduct **model** first (the book_product plugin); falls back
    to the legacy ``book.*`` metafields only when no BookProduct row exists.
    Both paths are lazy + fail-soft.
    """
    from urllib.parse import urlencode

    from django.utils.text import slugify

    model_specs = _book_specs_from_model(slug, slugify, urlencode)
    if model_specs is not None:
        return model_specs
    return _book_specs_from_metafields(slug, slugify, urlencode)


def _book_specs_from_model(slug, slugify, urlencode):  # noqa: PLR0911 — flat field map
    if not app_registry.is_active('book_product'):
        return None
    try:
        from plugins.installed.book_product.facets import value_facet_url
        from plugins.installed.book_product.models import BookProduct
    except Exception:  # noqa: BLE001 — plugin absent
        return None
    try:
        book = BookProduct.objects.select_related('product').filter(product__slug=slug).first()
    except Exception:  # noqa: BLE001
        return None
    if book is None:
        return None

    # Each value links to its facet landing page (book_product) — the PDP's
    # book attributes are browsable like categories.
    def _link(prefix, val):
        return f'/{prefix}/{slugify(val)}/' if val else ''

    series = f'{book.series} ({book.series_position})' if book.series_position else book.series
    rows = [
        ('Author', book.author, _link('author', book.author)),
        ('Publisher', book.publisher, _link('publisher', book.publisher)),
        ('Imprint', book.imprint, _link('imprint', book.imprint)),
        ('Published', book.publication_date.strftime('%B %Y') if book.publication_date else '', ''),
        (
            'Format',
            book.get_print_type_display() if book.print_type else '',
            value_facet_url('format', book.print_type),
        ),
        ('Paper', book.get_paper_type_display() if book.paper_type else '', ''),
        ('Pages', str(book.page_count) if book.page_count else '', ''),
        ('Language', book.language, value_facet_url('language', book.language)),
        ('Edition', book.edition, ''),
        ('Series', series, _link('series', book.series)),
    ]
    return [
        {'label': lbl, 'value': str(val), 'link': link}
        for lbl, val, link in rows
        if val not in (None, '')
    ]


def _book_specs_from_metafields(slug, slugify, urlencode):
    if not app_registry.is_active('metafields'):
        return []
    try:
        from plugins.installed.catalog.models import Product
        from plugins.installed.metafields.models import Metafield

        product = Product.objects.filter(slug=slug).first()
        if product is None:
            return []
        meta = Metafield.objects.for_obj(product, ns='book')
    except Exception:  # noqa: BLE001
        return []
    out = []
    for key, label, link_kind in _BOOK_SPEC_FIELDS:
        value = meta.get(f'book.{key}') or meta.get(key)
        if value in (None, ''):
            continue
        spec = {'label': label, 'value': str(value), 'link': ''}
        if link_kind == 'author':
            spec['link'] = f'/author/{slugify(str(value))}/'
        elif link_kind == 'publisher':
            spec['link'] = '/products/?' + urlencode({'publisher': str(value)})
        out.append(spec)
    return out


def _related_products(current_slug: str, limit: int = 4, *, request=None) -> list[dict]:
    """'You might also like' for the PDP — candidates contributed by
    ai_assistant via SIMILAR_PRODUCTS, reordered per visitor. No subscriber
    (plugin disabled) → [] and the section self-hides."""
    try:
        from morpheus.core import MorpheusEvents, hook_registry
        from plugins.installed.catalog.models import Product

        product = Product.objects.filter(slug=current_slug).first()
        if product is None:
            return []
        rows = hook_registry.filter(
            MorpheusEvents.SIMILAR_PRODUCTS, [], product=product, limit=limit
        )
        if request is not None and rows:
            rows = hook_registry.filter(
                MorpheusEvents.PRODUCT_LIST_REORDER,
                value=list(rows),
                request=request,
                surface='related',
            )
    except Exception:  # noqa: BLE001
        return []
    from plugins.installed.catalog.shopper_price import shown_price, signed_in

    customer = signed_in(request)
    out = []
    for p in rows:
        primary = p.primary_image
        price = shown_price(p, customer=customer)
        out.append(
            {
                'id': str(p.id),
                'name': p.name,
                'slug': p.slug,
                'price': {'amount': str(price.amount), 'currency': str(price.currency)}
                if price
                else None,
                'primaryImage': {
                    'url': primary.image.url if primary and primary.image else '',
                    'altText': (primary.alt_text or p.name) if primary else p.name,
                }
                if primary
                else None,
            }
        )
    return out


def language_prefix(request) -> str:
    """`/sr` while serving the Serbian tree — see `core.utils.i18n`."""
    from core.utils.i18n import language_prefix as _language_prefix

    return _language_prefix(request)


def search_results_path(request) -> str:
    """Where a keyword search lands, in the visitor's language.

    The catalogue's listing unless an app whose inventory is not the catalogue
    answers `STOREFRONT_SEARCH_PATH` — on the travel store every search went to
    an empty product grid while 125 experiences sat at /bookings/.
    """
    path = '/products/'
    try:
        answer = hook_registry.filter(MorpheusEvents.STOREFRONT_SEARCH_PATH, path, request=request)
        if isinstance(answer, str) and answer.startswith('/') and not answer.startswith('//'):
            path = answer
    except Exception:  # noqa: BLE001 — a broken subscriber falls back to the catalogue
        pass
    return f'{language_prefix(request)}{path}'


def search(request):
    q = request.GET.get('q', '').strip()
    use_semantic = request.GET.get('mode') == 'semantic'

    # SEARCH_PERFORMED is fired where the result count is authoritative, so it
    # carries a real `result_count` (the zero_search collector needs the miss
    # count). A keyword search bounces to /products/ which fires there; the
    # semantic branch below fires once its results are resolved. Firing here —
    # before either search runs — would double-count and lose the count.

    # A plain keyword search bounces to the store's results page so it lands on
    # the rich listing. A query-less /search/ falls through to render the
    # mood-search landing (the empty-state panel).
    if q and not use_semantic:
        from urllib.parse import urlencode

        from django.shortcuts import redirect as _redirect

        return _redirect(f'{search_results_path(request)}?{urlencode({"q": q})}')

    data = (
        internal_graphql(
            """
        query SemanticSearch($query: String!) {
          semanticSearch(query: $query) {
            products { id name slug price { amount currency } primaryImage { url } }
            explanation
          }
        }
    """,
            variables={'query': q},
            request=request,
        )
        if q
        else None
    )
    result = (
        (data or {}).get('semanticSearch', {}) if data else {'products': [], 'explanation': None}
    )

    if q and use_semantic:
        # Server-side analytics + zero_search truth (ad-blocker-proof), fired
        # once the semantic result set — and thus the real hit count — is known.
        with contextlib.suppress(Exception):
            hook_registry.fire(
                MorpheusEvents.SEARCH_PERFORMED,
                query=q,
                result_count=len(result.get('products') or []),
                request=request,
            )

    search_items = [
        {
            'name': p.get('name', ''),
            'url': request.build_absolute_uri(f'/products/{p.get("slug", "")}/'),
            'image': (p.get('primaryImage') or {}).get('url', ''),
        }
        for p in (result.get('products') or [])
    ]
    breadcrumb_items = [
        {'name': gettext('Home'), 'url': request.build_absolute_uri('/')},
        {'name': gettext('Search'), 'url': request.build_absolute_uri(request.path)},
    ]
    return render(
        request,
        'storefront/search.html',
        {
            'query': q,
            'result': result,
            'semantic': use_semantic,
            'search_items': search_items,
            'breadcrumb_items': breadcrumb_items,
            'seo_title': (
                gettext('Search results for %(q)s') % {'q': q} if q else gettext('Search')
            ),
            'seo_description': gettext('Search results for "%(q)s" at %(store)s.')
            % {'q': q, 'store': store_name()}
            if q
            else gettext('Search %(store)s.') % {'store': store_name()},
        },
    )


# Editorial intros for genre landing pages. Category.description wins.
_CATEGORY_INTROS = {
    'fiction': {
        'eyebrow': 'On the shelf — fiction',
        'lede': "Contemporary literary novels we couldn't put down. Slow-burn debuts, "
        'patient experiments in form, and the occasional re-read of something we still mean.',
    },
    'nonfiction': {
        'eyebrow': 'On the shelf — non-fiction',
        'lede': 'Subject-matter we wanted to live with for a week. Cultural history, science writing '
        "that earns its metaphors, and ideas books that don't mistake length for depth.",
    },
    'poetry': {
        'eyebrow': 'On the shelf — poetry',
        'lede': 'Pamphlets, debut collections, and chapbook-thin volumes you can finish in a sitting '
        'and reopen for years. Read aloud at least once.',
    },
    'essays': {
        'eyebrow': 'On the shelf — essays',
        'lede': 'Long-form personal and cultural essays. The kind that show up in an annual best-of '
        'and earn the placement.',
    },
    'art-design': {
        'eyebrow': 'On the shelf — art & design',
        'lede': 'Monographs and field guides. Books that teach you how to look, then make you want to.',
    },
    'children': {
        'eyebrow': 'On the shelf — children',
        'lede': 'Picture books, board books, and early-reader stories that hold up to the 200-times test.',
    },
}


def _attach_book_authors(products) -> None:
    """Attach ``.author_name`` to each product for the card grid (no N+1).
    BookProduct model first; legacy book.author metafield fills any gaps."""
    for p in products:
        p.author_name = ''
    if not products:
        return
    by_id = {str(p.id): p for p in products}
    try:
        if app_registry.is_active('book_product'):
            from plugins.installed.book_product.models import BookProduct  # noqa: PLC0415

            for pid, author in (
                BookProduct.objects.filter(product_id__in=list(by_id))
                .exclude(author='')
                .values_list('product_id', 'author')
            ):
                target = by_id.get(str(pid))
                if target is not None:
                    target.author_name = author
    except Exception:  # noqa: BLE001
        pass
    missing = [pid for pid, p in by_id.items() if not p.author_name]
    if missing and app_registry.is_active('metafields'):
        try:
            from django.contrib.contenttypes.models import ContentType  # noqa: PLC0415
            from plugins.installed.catalog.models import Product  # noqa: PLC0415
            from plugins.installed.metafields.models import Metafield  # noqa: PLC0415

            ct = ContentType.objects.get_for_model(Product)
            for m in Metafield.objects.filter(
                content_type=ct, namespace='book', key='author', object_id__in=missing
            ):
                target = by_id.get(m.object_id)
                if target is not None and not target.author_name:
                    target.author_name = m.typed_value or ''
        except Exception:  # noqa: BLE001 — card metadata is best-effort
            pass


def _listing_description(name: str, products, limit: int = 155) -> str:
    """`<name>: <first products>.` — for a listing nobody described.

    Built from what the page lists, so it never promises more than it shows;
    empty when even one product name will not fit a search snippet.
    """
    shown: list[str] = []
    for product in products:
        if len(name) + 2 + len(', '.join([*shown, product.name])) + 1 > limit:
            break
        shown.append(product.name)
    return f'{name}: {", ".join(shown)}.' if shown else ''


def category_detail(request, slug):
    """Category landing — products + editorial framing."""
    from morpheus.app.views import Http404
    from plugins.installed.catalog.models import Category, Product

    # Active only: a deactivated category answered 200, indexable, under a
    # canonical naming itself — a page the merchant had taken down.
    from core.i18n.services import overlay_translation

    category = overlay_translation(Category.objects.filter(slug=slug, is_active=True).first())
    if category is None:
        # Old genre-categories were migrated to /genre/<slug>/ — 301 so indexed
        # /category/<slug>/ URLs + bookmarks keep their link equity. Only to a
        # genre with books on it: redirecting to an empty shelf is a 301 into a
        # soft 404.
        from django.shortcuts import redirect  # noqa: PLC0415

        try:
            if app_registry.is_active('book_product'):
                from plugins.installed.book_product.models import Genre  # noqa: PLC0415

                if Genre.objects.filter(
                    slug=slug, is_active=True, books__product__status='active'
                ).exists():
                    return redirect(f'{language_prefix(request)}/genre/{slug}/', permanent=True)
        except Exception:  # noqa: BLE001 — book_product may be disabled
            pass
        raise Http404
    # Products whose primary category, or a category they are cross-listed in,
    # is this one or one of its active subcategories (catalog/category_tree.py).
    from plugins.installed.catalog.category_tree import in_categories  # noqa: PLC0415

    sort = (request.GET.get('sort') or 'for_you').strip()
    sort_map = {
        'for_you': ('-is_featured', '-created_at'),
        'featured': ('-is_featured', '-created_at'),
        'newest': ('-created_at',),
        'price_asc': ('price',),
        'price_desc': ('-price',),
        'name': ('name',),
    }
    order = sort_map.get(sort, sort_map['for_you'])
    qs = (
        Product.objects.shoppable()
        .filter(in_categories([category]))
        .select_related('category')
        # A card's primary_image and is_free read these: no query per card.
        .prefetch_related('images', 'variants')
        .distinct()
        .order_by(*order)
    )
    page_obj = _paginate(qs, 24, request)
    products = list(page_obj.object_list)

    if sort == 'for_you':
        products = hook_registry.filter(
            MorpheusEvents.PRODUCT_LIST_REORDER,
            value=products,
            request=request,
            surface='category_plp',
        )
        products = _surface_reorder(request, 'category_list', products)

    _attach_book_authors(products)
    intro = _CATEGORY_INTROS.get(slug, {})
    breadcrumb_items = [
        {'name': gettext('Home'), 'url': request.build_absolute_uri('/')},
        {'name': catalogue_label(), 'url': request.build_absolute_uri('/products/')},
        # Its active parents, root first, then the category itself.
        *category_crumbs(category, request),
    ]
    collection_items = [
        {
            'name': p.name,
            'url': request.build_absolute_uri(f'/products/{p.slug}/'),
            'image': (
                p.primary_image.image.url
                if p.primary_image and getattr(p.primary_image, 'image', None)
                else ''
            ),
        }
        for p in products[:30]
    ]
    # Staff admin-bar deep-link: edit this category in the dashboard.
    active_edit_url = ''
    if request.user.is_authenticated and request.user.is_staff:
        from django.urls import reverse  # noqa: PLC0415

        active_edit_url = reverse(
            'admin_dashboard:category_edit', kwargs={'category_id': category.pk}
        )
    return render(
        request,
        'storefront/category_detail.html',
        {
            'category': category,
            'active_edit_url': active_edit_url,
            'active_edit_label': 'Edit category',
            'products': products,
            'page_obj': page_obj,
            'sort': sort,
            'sort_options': [
                ('for_you', 'For You'),
                ('featured', 'Featured'),
                ('newest', 'Newest'),
                ('price_asc', 'Price: low to high'),
                ('price_desc', 'Price: high to low'),
                ('name', 'Title A–Z'),
            ],
            # Kind eyebrow — same vocabulary as the other shelf pages
            # (Collection / Genre / Author / Tag), was a convoluted
            # description-dependent expression that always said "On the shelf".
            'intro_eyebrow': intro.get('eyebrow', 'Category'),
            'intro_lede': category.description or intro.get('lede', ''),
            'breadcrumb_items': breadcrumb_items,
            'collection_items': collection_items,
            'seo_object': category,
            'seo_title': f'{category.name}',
            'seo_description': (
                category.description
                or intro.get('lede', '')[:160]
                or _listing_description(category.name, products)
            ),
            'seo_og_type': 'website',
        },
    )


def collection_detail(request, slug):
    """Collection landing page — clean SEO URL /collection/<slug>/ for a
    curated merchandising set (vs the hierarchical /category/<slug>/).
    Reuses category_detail.html (it only reads .name + .description,
    which Collection has)."""
    from morpheus.app.views import Http404
    from plugins.installed.catalog.models import Collection, Product

    collection = Collection.objects.filter(slug=slug, is_active=True).first()
    if collection is None:
        raise Http404
    sort = (request.GET.get('sort') or 'for_you').strip()
    sort_map = {
        'for_you': ('-is_featured', '-created_at'),
        'featured': ('-is_featured', '-created_at'),
        'newest': ('-created_at',),
        'price_asc': ('price',),
        'price_desc': ('-price',),
        'name': ('name',),
    }
    qs = (
        Product.objects.shoppable()
        .filter(collections=collection)
        .select_related('category')
        .prefetch_related('images', 'variants')
        .order_by(*sort_map.get(sort, sort_map['for_you']))
    )
    page_obj = _paginate(qs, 24, request)
    products = list(page_obj.object_list)

    if sort == 'for_you':
        products = hook_registry.filter(
            MorpheusEvents.PRODUCT_LIST_REORDER,
            value=products,
            request=request,
            surface='collection_plp',
        )
        products = _surface_reorder(request, 'collection_list', products)

    _attach_book_authors(products)
    breadcrumb_items = [
        {'name': gettext('Home'), 'url': request.build_absolute_uri('/')},
        {'name': catalogue_label(), 'url': request.build_absolute_uri('/products/')},
        {'name': collection.name, 'url': request.build_absolute_uri(request.path)},
    ]
    collection_items = [
        {
            'name': p.name,
            'url': request.build_absolute_uri(f'/products/{p.slug}/'),
            'image': (
                p.primary_image.image.url
                if p.primary_image and getattr(p.primary_image, 'image', None)
                else ''
            ),
        }
        for p in products[:30]
    ]
    # Staff admin-bar deep-link: edit this collection in the dashboard.
    active_edit_url = ''
    if request.user.is_authenticated and request.user.is_staff:
        from django.urls import reverse  # noqa: PLC0415

        active_edit_url = reverse(
            'admin_dashboard:collection_edit', kwargs={'collection_id': collection.pk}
        )
    return render(
        request,
        'storefront/category_detail.html',
        {
            'category': collection,
            'active_edit_url': active_edit_url,
            'active_edit_label': 'Edit collection',
            'products': products,
            'page_obj': page_obj,
            'sort': sort,
            'sort_options': [
                ('for_you', 'For You'),
                ('featured', 'Featured'),
                ('newest', 'Newest'),
                ('price_asc', 'Price: low to high'),
                ('price_desc', 'Price: high to low'),
                ('name', 'Title A–Z'),
            ],
            'intro_eyebrow': 'Collection',
            'intro_lede': collection.description or '',
            'breadcrumb_items': breadcrumb_items,
            'collection_items': collection_items,
            'seo_object': collection,
            'seo_title': f'{collection.name}',
            'seo_description': (collection.description or '')[:160],
            'seo_og_type': 'website',
        },
    )


def author_detail(request, slug):
    """Author landing page — bibliography + optional bio."""
    from morpheus.app.views import Http404

    if not app_registry.is_active('book_product'):
        raise Http404
    from plugins.installed.book_product.compat import product_ids_for, resolve_slug
    from plugins.installed.catalog.models import Product

    # No broad `except → Http404` here any more: it turned every bug on this
    # page into a "not found" — logged as a missing URL, never as the error it
    # was. A real failure now surfaces (and reaches the error log).
    match = resolve_slug('author', slug)
    if match is None:
        raise Http404
    author_name = match
    bibliography = list(
        Product.objects.filter(id__in=product_ids_for('author', match), status='active')
        .order_by('-is_featured', '-created_at')
        .prefetch_related('images', 'variants')
    )

    # Per-visitor merchandising: surface the books this visitor is most likely
    # to buy first (no-op without consent/history/personalisation plugin).
    from morpheus.core import MorpheusEvents, hook_registry

    bibliography = hook_registry.filter(
        MorpheusEvents.PRODUCT_LIST_REORDER, value=bibliography, request=request, surface='author'
    )

    bio_page = None
    try:
        if app_registry.is_active('cms'):
            from plugins.installed.cms.models import Page

            bio_page = Page.objects.filter(
                slug=f'author-{slug}', state='published', metadata__category='author'
            ).first()
    except Exception:  # noqa: BLE001
        pass
    # An author whose books are all withdrawn, with no biography either, is a
    # page with nothing on it: the same answer as an author we never stocked.
    if not bibliography and bio_page is None:
        raise Http404

    bib_items = [
        {
            'name': p.name,
            'url': request.build_absolute_uri(f'/products/{p.slug}/'),
            'image': (
                p.primary_image.image.url
                if p.primary_image and getattr(p.primary_image, 'image', None)
                else ''
            ),
        }
        for p in bibliography[:30]
    ]
    breadcrumb_items = [
        {'name': gettext('Home'), 'url': request.build_absolute_uri('/')},
        {'name': catalogue_label(), 'url': request.build_absolute_uri('/products/')},
        {'name': author_name, 'url': request.build_absolute_uri(request.path)},
    ]
    # Merchant-editable per-author SEO + intro (Book taxonomies dashboard).
    book_term = None
    try:
        if app_registry.is_active('book_product'):
            from plugins.installed.book_product.models import BookTaxonomyTerm

            book_term = BookTaxonomyTerm.objects.filter(taxonomy='author', slug=slug).first()
    except Exception:  # noqa: BLE001
        book_term = None
    default_desc = (
        bio_page.excerpt
        if bio_page and bio_page.excerpt
        else f'Books by {author_name} at {store_name()}.'
    )
    return render(
        request,
        'storefront/author_detail.html',
        {
            'author_name': author_name,
            'author_slug': slug,
            'bibliography': bibliography,
            'bib_items': bib_items,
            'breadcrumb_items': breadcrumb_items,
            'bio_page': bio_page,
            'book_term': book_term,
            'seo_title': (
                book_term.meta_title if book_term and book_term.meta_title else f'{author_name}'
            ),
            'seo_description': (
                book_term.meta_description
                if book_term and book_term.meta_description
                else default_desc
            )[:160],
            'seo_og_type': 'profile',
            # A biography with no books in print is held out of the index.
            'seo_item_count': len(bibliography),
        },
    )


def staff_picks(request):
    """Curated staff picks — Collection-backed."""
    from plugins.installed.catalog.models import Product
    from plugins.installed.storefront.services import staff_picks_collection

    collection = staff_picks_collection()
    products = []
    if collection is not None:
        products = list(
            Product.objects.shoppable()
            .filter(collections=collection)
            .order_by('-is_featured', '-created_at')
            .prefetch_related('images', 'variants')[:30]
        )
    description = (
        collection.description
        if collection and collection.description
        else 'A small rotating shelf of titles we’d hand a friend without hesitation.'
    )
    pick_items = [
        {
            'name': p.name,
            'url': request.build_absolute_uri(f'/products/{p.slug}/'),
            'image': (
                p.primary_image.image.url
                if p.primary_image and getattr(p.primary_image, 'image', None)
                else ''
            ),
        }
        for p in products[:30]
    ]
    breadcrumb_items = [
        {'name': gettext('Home'), 'url': request.build_absolute_uri('/')},
        {'name': gettext('Staff picks'), 'url': request.build_absolute_uri(request.path)},
    ]
    return render(
        request,
        'storefront/staff_picks.html',
        {
            'collection': collection,
            'products': products,
            'pick_items': pick_items,
            'breadcrumb_items': breadcrumb_items,
            'seo_object': collection,
            'seo_title': gettext('Staff picks'),
            'seo_description': description[:160],
            'seo_og_type': 'website',
            # A shelf with nothing on it is held out of the index (and the
            # sitemap leaves it out — storefront/sitemap.py).
            'seo_item_count': len(products),
        },
    )


def categories(request):
    """The catalogue's category index.

    The book vertical replaces categories with genres, so when `book_product`
    is installed this 301s to `/genres/` to preserve SEO + bookmarks. That
    redirect used to be unconditional — a book-vertical decision hardcoded in
    the shell — which meant every non-book store served a permanent redirect to
    a route only an optional plugin mounts, while `seo/services/sitemaps.py`
    went on advertising `/categories/` in the sitemap. On the Montenegro
    marketplace that shipped a sitemap url redirecting to a page titled
    "Genres", and the index this view renders had been dead since the migration
    even though both themes still carry `categories.html`.
    """
    if app_registry.is_active('book_product'):
        from django.shortcuts import redirect  # noqa: PLC0415

        return redirect(f'{language_prefix(request)}/genres/', permanent=True)

    data = (
        internal_graphql(
            """
        query Categories {
          categories(topLevel: true, first: 50) {
            id name slug image { url }
          }
        }
    """,
            request=request,
        )
        or {}
    )
    # Only categories with something on them, here or further down the tree:
    # the travel store's index linked seven categories that each said "Nothing
    # here yet" — an index of soft 404s.
    from plugins.installed.catalog.models import Category  # noqa: PLC0415
    from plugins.installed.storefront.services import stocked_category_ids  # noqa: PLC0415

    stocked = stocked_category_ids()
    showing = {
        c.slug
        for c in Category.objects.filter(is_active=True, parent__isnull=True)
        if stocked & set(c.get_descendants(include_self=True).values_list('pk', flat=True))
    }
    cats = [c for c in data.get('categories', []) if c.get('slug') in showing]
    # `/category/<slug>/` is the indexed detail route both themes link to; the
    # `?category=` form is the legacy duplicate the SEO audit flagged, so the
    # ItemList must not name a different url than the anchors around it.
    cat_items = [
        {
            'name': c.get('name', ''),
            'url': request.build_absolute_uri(f'/category/{c.get("slug", "")}/'),
            'image': (c.get('image') or {}).get('url', ''),
        }
        for c in cats
    ]
    breadcrumb_items = [
        {'name': gettext('Home'), 'url': request.build_absolute_uri('/')},
        {'name': gettext('Categories'), 'url': request.build_absolute_uri(request.path)},
    ]
    return render(
        request,
        'storefront/categories.html',
        {
            'categories': cats,
            'cat_items': cat_items,
            'breadcrumb_items': breadcrumb_items,
            # Clean page name only — the head document applies the brand
            # (ADR 0007); the old view hardcoded "Categories — dot books".
            'seo_title': gettext('Categories'),
            'seo_description': 'Browse every category in the shop.',
            'seo_og_type': 'website',
            'seo_item_count': len(cats),
        },
    )


def quick_search(request):
    """JSON for the topbar search dropdown: `results` (up to 6 products) and
    `groups` (matching landing pages: categories, collections and whatever apps
    add through SEARCH_SUGGESTIONS). Both empty for queries < 2 chars.
    `storefront/search_suggest.py` decides what matches.
    """
    from django.http import JsonResponse

    from plugins.installed.catalog.shopper_price import shown_price, signed_in
    from plugins.installed.storefront import search_suggest

    q = (request.GET.get('q') or '').strip()[:100]
    if len(q) < 2:
        return JsonResponse({'results': [], 'groups': []})
    terms = search_suggest.words(q)

    try:
        rows = search_suggest.products(q, terms)
    except Exception:  # noqa: BLE001
        logger.exception('quick_search: product suggestions failed')
        rows = []
    try:
        groups = search_suggest.catalog_groups(terms)
    except Exception:  # noqa: BLE001
        logger.exception('quick_search: catalog suggestions failed')
        groups = []
    groups = hook_registry.filter(MorpheusEvents.SEARCH_SUGGESTIONS, groups, query=q, words=terms)

    results = []
    for p in rows:
        img = ''
        primary = p.primary_image
        if primary and getattr(primary, 'image', None):
            try:
                img = primary.image.url
            except Exception:  # noqa: BLE001
                img = ''
        price_str = ''
        # The price the PDP and the cart give this shopper, so the dropdown
        # never over/undersells.
        price = shown_price(p, customer=signed_in(request))
        if price:
            try:
                price_str = (
                    f'${price.amount:.2f}'
                    if str(price.currency) == 'USD'
                    else f'{price.currency} {price.amount}'
                )
            except Exception:  # noqa: BLE001
                price_str = ''
        results.append(
            {
                'id': str(p.id),
                'name': p.name,
                'slug': p.slug,
                'price': price_str,
                'image_url': img,
            }
        )
    return JsonResponse({'results': results, 'groups': groups})
