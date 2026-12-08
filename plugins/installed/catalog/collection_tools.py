"""Linda's tools for collections: the curated shelves at /collection/<slug>/."""

from __future__ import annotations

from morpheus.core import ToolError, ToolResult, tool

_FIELDS = {
    'description': {'type': 'string'},
    'is_active': {'type': 'boolean', 'description': 'False hides it from the shop.'},
    'is_featured': {'type': 'boolean', 'description': 'Shown on the home page.'},
    'sort_order': {'type': 'integer', 'minimum': 0},
    'image': {
        'type': 'string',
        'description': (
            "The address of a picture in this store's media (media.search). '' removes it."
        ),
    },
    'add_products': {
        'type': 'array',
        'items': {'type': 'string'},
        'description': 'SKUs or slugs.',
    },
    'remove_products': {
        'type': 'array',
        'items': {'type': 'string'},
        'description': 'SKUs or slugs.',
    },
}


def _find(slug: str):
    from plugins.installed.catalog.models import Collection

    row = Collection.objects.filter(slug=(slug or '').strip()).first()
    if row is None:
        raise ToolError(f'No collection has the slug {slug!r}.')
    return row


def _row(c, *, products: bool = False) -> dict:
    out = {
        'slug': c.slug,
        'name': c.name,
        'is_active': c.is_active,
        'is_featured': c.is_featured,
        'sort_order': c.sort_order,
        'products': c.products.count(),
    }
    if products:
        out['description'] = c.description
        out['image'] = c.image.url if c.image else ''
        out['product_list'] = [
            {'slug': p.slug, 'name': p.name, 'status': p.status}
            for p in c.products.order_by('name')[:200]
        ]
    return out


def _products(tokens) -> list:
    from django.db.models import Q

    from plugins.installed.catalog.models import Product

    found, unknown = [], []
    for tok in tokens or []:
        text = str(tok).strip()
        # A slug names one product; a SKU is tried only when no slug matches.
        row = (
            Product.objects.filter(slug=text).first()
            or Product.objects.filter(Q(sku__iexact=text) | Q(variants__sku__iexact=text)).first()
        )
        found.append(row) if row else unknown.append(text)
    if unknown:
        raise ToolError(f'No product with SKU or slug: {", ".join(unknown)}.')
    return found


def _save(c, fields: dict) -> ToolResult:
    from django.core.exceptions import ValidationError
    from django.db import transaction

    from plugins.installed.catalog.services import PublishError
    from plugins.installed.catalog.services._helpers import set_image

    add, remove = _products(fields.get('add_products')), _products(fields.get('remove_products'))
    for key in ('name', 'description', 'is_active', 'is_featured', 'sort_order'):
        if fields.get(key) is not None:
            setattr(c, key, fields[key])
    try:
        c.full_clean(exclude=['image'])
    except ValidationError as e:
        raise ToolError(' '.join(e.messages)) from None
    with transaction.atomic():
        try:
            if fields.get('image') is not None:
                set_image(c, fields['image'])
        except PublishError as e:
            raise ToolError(str(e)) from None
        c.save()
        c.products.add(*add)
        c.products.remove(*remove)
    return ToolResult(output=_row(c, products=True), display=f'Saved the collection {c.name}')


@tool(
    name='collections.list',
    description='List the collections, with how many products each holds.',
    scopes=['catalog.read'],
    schema={'type': 'object', 'properties': {}},
)
def collections_list_tool() -> ToolResult:
    from plugins.installed.catalog.models import Collection

    rows = [_row(c) for c in Collection.objects.order_by('sort_order', 'name')[:200]]
    return ToolResult(output={'collections': rows}, display=f'{len(rows)} collection(s)')


@tool(
    name='collections.get',
    description='One collection and the products in it.',
    scopes=['catalog.read'],
    schema={'type': 'object', 'properties': {'slug': {'type': 'string'}}, 'required': ['slug']},
)
def collections_get_tool(*, slug: str) -> ToolResult:
    return ToolResult(output=_row(_find(slug), products=True))


@tool(
    name='collections.create',
    description='Create a collection: a page of chosen products, optionally on the home page.',
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'name': {'type': 'string'},
            'slug': {'type': 'string', 'description': 'Made from the name when left out.'},
            **_FIELDS,
        },
        'required': ['name'],
    },
)
def collections_create_tool(*, name: str, slug: str = '', **fields) -> ToolResult:
    from django.utils.text import slugify

    from plugins.installed.catalog.models import Collection

    base = slugify(slug or name)[:190]
    if not base:
        raise ToolError('Give the collection a name or a slug in letters or numbers.')
    chosen, n = base, 2
    while Collection.objects.filter(slug=chosen).exists():
        chosen, n = f'{base}-{n}', n + 1
    return _save(Collection(slug=chosen), {**fields, 'name': name.strip()})


@tool(
    name='collections.update',
    description=(
        'Change a collection: its name, text, picture, place, whether it shows, or the '
        'products in it. Only the fields given change.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'slug': {'type': 'string'},
            'new_slug': {'type': 'string'},
            'name': {'type': 'string'},
            **_FIELDS,
        },
        'required': ['slug'],
    },
)
def collections_update_tool(*, slug: str, new_slug: str = '', **fields) -> ToolResult:
    row = _find(slug)
    if new_slug:
        row.slug = new_slug.strip()
    return _save(row, fields)


@tool(
    name='collections.delete',
    description='Delete a collection for good. Its products stay in the shop.',
    scopes=['catalog.write'],
    schema={'type': 'object', 'properties': {'slug': {'type': 'string'}}, 'required': ['slug']},
    requires_approval=True,
)
def collections_delete_tool(*, slug: str) -> ToolResult:
    row = _find(slug)
    # Whatever is limited to this collection (a coupon) would come to cover the whole shop.
    for rel in row._meta.related_objects:
        if rel.many_to_many and rel.related_model._meta.label != 'catalog.Product':
            users = [str(u) for u in getattr(row, rel.get_accessor_name()).all()[:5]]
            if users:
                kind = rel.related_model._meta.verbose_name
                raise ToolError(
                    f'This collection limits the {kind} {", ".join(users)}: change that first, '
                    'or it would apply to the whole shop.'
                )
    row.delete()
    return ToolResult(output={'deleted': slug}, display=f'Deleted the collection {row.name}')
