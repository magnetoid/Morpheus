"""The shop as a shopper's AI agent reads it (R14, v0.236.0).

`products.search` / `products.get` are the merchant's tools: drafts, SKUs,
vendors, stock. These two read only what the shop sells (`shoppable()`), at the
price a shopper pays (`shopper_price`, no customer), with availability in the
words a feed uses and no price for a product sold by quote. The storefront MCP
server runs them for anyone while the store allows it (agent_mcp's
`public_storefront_mcp`); Linda is never offered them (`gates.SHOPPER_PREFIXES`).
"""

from __future__ import annotations

from morpheus.core import ToolError, ToolResult, tool

MAX_RESULTS = 20


def _price(product):
    from core.quote_only import by_quote  # noqa: PLC0415
    from plugins.installed.catalog.shopper_price import shopper_price  # noqa: PLC0415

    if by_quote(product):
        return None
    money = shopper_price(product)
    if money is None:
        return None
    return {'amount': f'{money.amount:.2f}', 'currency': str(money.currency)}


def _availability(product) -> str:
    from plugins.feed_mapping import availability_to_schema  # noqa: PLC0415

    return availability_to_schema(product).rsplit('/', 1)[-1]


def _image(product) -> str:
    image = (
        product.images.order_by('sort_order', '-is_primary', 'pk').first()
        if hasattr(product, 'images')
        else None
    )
    try:
        return image.image.url if image and image.image else ''
    except ValueError:  # an empty file field
        return ''


def _card(product, *, full: bool = False) -> dict:
    from core.text import clip, plain_text  # noqa: PLC0415

    card = {
        # What cart.add_item takes (`product_id`), with no SKU.
        'product_id': str(product.pk),
        'name': product.name,
        'slug': product.slug,
        'url': f'/products/{product.slug}/',
        'summary': clip(plain_text(product.short_description or ''), 300),
        'price': _price(product),
        'availability': _availability(product),
        'category': product.category.name if product.category_id else '',
        'image': _image(product),
    }
    if full:
        card['description'] = clip(plain_text(product.description or ''), 4000)
        card['variants'] = _variants(product)
    return card


def _money(money):
    if money is None:
        return None
    return {'amount': f'{money.amount:.2f}', 'currency': str(money.currency)}


def _variants(product) -> list[dict]:
    """The forms a product is sold in, each with the `variant_id` cart.add_item
    takes; empty for one sold in one form (its hidden Default edition)."""
    from core.quote_only import by_quote  # noqa: PLC0415
    from plugins.installed.catalog.shopper_price import shopper_price  # noqa: PLC0415
    from plugins.installed.catalog.variants import is_default_variant  # noqa: PLC0415

    quote = by_quote(product)
    return [
        {
            'variant_id': str(variant.pk),
            'name': variant.name,
            'price': None if quote else _money(shopper_price(product, variant=variant)),
        }
        for variant in product.variants.order_by('name', 'pk')
        if not is_default_variant(variant)
    ]


def _shoppable():
    from plugins.installed.catalog.models import Product  # noqa: PLC0415

    return Product.objects.shoppable().select_related('category')


@tool(
    name='shop.search_products',
    description=(
        "Search what this shop sells. Returns each product's name, link, short "
        'summary, price (none when sold by quote), availability and picture. '
        'Narrow by `query` words and a `category` slug.'
    ),
    scopes=['shop.read'],
    schema={
        'type': 'object',
        'properties': {
            'query': {'type': 'string', 'maxLength': 200},
            'category': {'type': 'string', 'maxLength': 200},
            'limit': {'type': 'integer', 'minimum': 1, 'maximum': MAX_RESULTS, 'default': 10},
        },
    },
)
def shop_search_products_tool(
    *, query: str = '', category: str = '', limit: int = 10
) -> ToolResult:
    from plugins.installed.catalog.category_tree import in_categories  # noqa: PLC0415
    from plugins.installed.catalog.models import Category  # noqa: PLC0415
    from plugins.installed.catalog.search.fulltext import search  # noqa: PLC0415

    qs = _shoppable()
    order = ['-is_featured', 'name']
    if (query or '').strip():
        # The shop's own search (accents folded, every word), best match first.
        qs = search(qs, query)
        order = ['-search_rank', *order]
    if category:
        found = Category.objects.filter(slug=category, is_active=True).first()
        # A subquery, not a join: a cross-listed product would come back once per
        # matching category and take more than one place in the limit.
        in_tree = _shoppable().filter(in_categories([found])).values('pk') if found else None
        qs = qs.filter(pk__in=in_tree) if found else qs.none()
    limit = max(1, min(int(limit or 10), MAX_RESULTS))
    products = list(qs.order_by(*order)[:limit])
    return ToolResult(output={'products': [_card(p) for p in products]})


@tool(
    name='shop.get_product',
    description=(
        'One product this shop sells, by its `slug` (from shop.search_products): '
        'name, link, description, price (none when sold by quote), availability, picture '
        "and the forms it is sold in. Add it to a cart with its `product_id`, or a form's "
        '`variant_id`.'
    ),
    scopes=['shop.read'],
    schema={
        'type': 'object',
        'properties': {'slug': {'type': 'string', 'maxLength': 255}},
        'required': ['slug'],
    },
)
def shop_get_product_tool(*, slug: str) -> ToolResult:
    product = _shoppable().filter(slug=slug).first()
    if product is None:
        raise ToolError('No product the shop sells has that slug.')
    return ToolResult(output=_card(product, full=True))
