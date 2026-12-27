from datetime import datetime

import strawberry
import strawberry_django

from plugins.installed.catalog import models


def _structured_data_json(obj) -> str:
    """JSON-LD for one object, asked for rather than imported.

    Catalog used to reach into the seo app's private helpers for this, which is
    the wrong direction (a disabled or absent SEO app would then break a GraphQL
    field). Now catalog fires an event and whoever owns structured data answers;
    with no answer the field is an empty object, which is a valid response.
    """
    import json

    from core.hooks import MorpheusEvents, hook_registry

    try:
        data = hook_registry.filter(MorpheusEvents.SEO_STRUCTURED_DATA_FOR_OBJECT, None, obj=obj)
        return json.dumps(data, ensure_ascii=False, default=str) if data else '{}'
    except Exception:  # noqa: BLE001 — a GraphQL field must not 500 over metadata
        return '{}'


@strawberry.type
class ImageType:
    url: str
    alt_text: str | None = None
    is_primary: bool | None = None
    sort_order: int | None = None  # 0=front cover, 1=back cover, ≥2=slider
    webp_url: str | None = None  # null when no WebP variant exists yet


@strawberry_django.type(models.Category)
class CategoryType:
    id: strawberry.ID = strawberry.field(description='Unique category identifier (UUID)')
    name: str = strawberry.field(description='Category display name')
    slug: str = strawberry.field(description='URL-safe identifier for deep linking')
    description: str = strawberry.field(
        description='Short intro: shown above the products and used as the meta description'
    )
    long_description: str = strawberry.field(
        description='Full description shown below the products (sanitized HTML)'
    )
    is_active: bool = strawberry.field(description='Whether this category is active')

    @strawberry.field
    def image(self) -> ImageType | None:
        if not self.image:
            return None
        return ImageType(url=self.image.url, alt_text=self.name)

    @strawberry.field(description='Schema.org JSON-LD structured data for SEO')
    def structured_data(self) -> str:
        return _structured_data_json(self)


@strawberry_django.type(models.AttributeGroup)
class AttributeGroupType:
    id: strawberry.ID
    name: str
    slug: str


@strawberry_django.type(models.Attribute)
class AttributeType:
    id: strawberry.ID
    name: str
    slug: str
    input_type: str
    is_variant: bool
    is_filterable: bool


@strawberry_django.type(models.AttributeValue)
class AttributeValueType:
    id: strawberry.ID
    name: str
    slug: str
    value: str


from core.graphql.types import MoneyType  # noqa: E402 — deliberate late import
from core.quote_only import by_quote  # noqa: E402 — same late-import block
from plugins.installed.catalog.shopper_price import (  # noqa: E402 — same late-import block
    shopper_price,
    shown_price,
    signed_in,
)


def _customer(info):
    """The signed-in customer asking, or None."""
    context = getattr(info, 'context', None)
    if isinstance(context, dict):
        return signed_in(context.get('request'))
    return signed_in(getattr(context, 'request', None))


def _price_hidden(product, info) -> bool:
    """A product sold by quote states no price to a shopper; staff and a token that may
    read the catalogue still see the one the merchant keeps on it, and so does everyone while
    the store shows it as a guide. The caller is asked about once per request."""
    from api.graphql_permissions import get_request, has_scope
    from core.quote_only import price_hidden

    context = getattr(info, 'context', None)
    if not price_hidden(product, context if isinstance(context, dict) else None):
        return False
    request = get_request(info)
    may_read = getattr(request, '_morph_reads_catalog', None)
    if may_read is None:
        may_read = has_scope(info, 'catalog.read')
        if request is not None:
            request._morph_reads_catalog = may_read
    return not may_read


def _money(price) -> MoneyType:
    return MoneyType(amount=str(price.amount), currency=str(price.currency))


# schema.org availability values a shopper can still act on (buy, back-order,
# pre-order) — `agentMetadata.inStock` is True for these only.
_BUYABLE = frozenset(
    {
        'https://schema.org/InStock',
        'https://schema.org/BackOrder',
        'https://schema.org/PreOrder',
        'https://schema.org/LimitedAvailability',
    }
)


@strawberry_django.type(models.Collection)
class CollectionType:
    id: strawberry.ID
    name: str
    slug: str
    description: str
    is_featured: bool

    @strawberry.field
    def image(self) -> ImageType | None:
        if not self.image:
            return None
        return ImageType(url=self.image.url, alt_text=self.name)


@strawberry_django.type(models.ProductVariant)
class ProductVariantType:
    id: strawberry.ID = strawberry.field(description='Unique variant identifier (UUID)')
    name: str = strawberry.field(description='Variant name')
    sku: str = strawberry.field(description='Stock Keeping Unit')
    size: str = strawberry.field(
        description="Free-text size label (e.g. 'XL', '300 ml'). Independent of the AttributeValue M2M."
    )
    is_active: bool = strawberry.field(description='Whether this variant is active')
    sort_order: int = strawberry.field(description='Display order (lower = first)')

    @strawberry.field(description='JSON dict of explicit price overrides per currency')
    def localized_prices(self, info: strawberry.Info) -> strawberry.scalars.JSON:
        return {} if _price_hidden(self.product, info) else self.localized_prices or {}

    # Shopify-parity fields (commit b74aaf9 + migration 0010).
    variant_type: str = strawberry.field(description='physical | digital | virtual')
    requires_shipping: bool = strawberry.field(
        description='When false, checkout skips the shipping step for this variant'
    )
    is_taxable: bool = strawberry.field(description='Per-variant taxability override')
    inventory_policy: str = strawberry.field(description='deny | continue (backorder behaviour)')
    barcode: str = strawberry.field(description='UPC / EAN / ISBN')

    @strawberry.field(
        description="Per-variant one-line description. Falls back to Product.short_description when the variant's own field is blank, so storefronts can render the field unconditionally."
    )
    def short_description(self) -> str:
        own = (getattr(self, 'short_description', '') or '').strip()
        if own:
            return own
        parent = getattr(self, 'product', None)
        return (getattr(parent, 'short_description', '') or '') if parent else ''

    @strawberry.field(
        description='Per-variant long-form description (HTML / Markdown). Falls back to Product.description when blank.'
    )
    def description(self) -> str:
        own = (getattr(self, 'description', '') or '').strip()
        if own:
            return own
        parent = getattr(self, 'product', None)
        return (getattr(parent, 'description', '') or '') if parent else ''

    @strawberry.field(
        description='Price of the variant. Falls back to Product.price when the variant has no override (Shopify-parity behaviour).'
    )
    def price(self, info: strawberry.Info) -> MoneyType | None:
        # Route through the price seam like ProductType.price + the charged leg
        # (orders/services._resolve_unit_price): a merchant pricing rule must
        # move the variant picker too, or the shopper is quoted one price on the
        # PDP headline and another in the variant selector (displayed≠charged).
        base = self.effective_price
        if base is None or (not base.amount and not self.is_free):
            return None
        if _price_hidden(self.product, info):
            return None
        price = shopper_price(self.product, variant=self, customer=_customer(info))
        return _money(price) if price is not None else None

    @strawberry.field(
        description="True for a copy given away: a download whose own price is 0, or, where the store gives print away (catalog's give_away_print), a printed copy with no price above 0 of a product priced 0. On any other variant that ships, 0 means it takes the product price."
    )
    def is_free(self) -> bool:
        return bool(self.is_free)

    @strawberry.field(
        description='True when the basket takes this edition: it is given away (isFree), or priced above 0 (its own price, else the product price). An edition nothing prices yet is refused, so a storefront offers no button for it.'
    )
    def is_for_sale(self) -> bool:
        return bool(self.is_for_sale)

    @strawberry.field(
        description='Compare-at (was-price) for the variant. Falls back to Product.compare_at_price when blank, so the strikethrough renders on per-product sales even if the variant has no override.'
    )
    def compare_at_price(self, info: strawberry.Info) -> MoneyType | None:
        if _price_hidden(self.product, info):
            return None
        if self.is_free:
            return None  # the book's was-price is not the free download's
        own = getattr(self, 'compare_at_price', None)
        if own:
            return MoneyType(amount=str(own.amount), currency=str(own.currency))
        parent = getattr(self, 'product', None)
        parent_cap = getattr(parent, 'compare_at_price', None) if parent else None
        if parent_cap:
            return MoneyType(amount=str(parent_cap.amount), currency=str(parent_cap.currency))
        return None

    @strawberry.field(
        description="EU Omnibus prior price: this variant's lowest price in the 30 days before its current reduction began. Null when it is not on sale, has no price of its own, or the store's price history does not reach back far enough to prove it."
    )
    def lowest_prior_price(self, info: strawberry.Info) -> MoneyType | None:
        if _price_hidden(self.product, info):
            return None
        from plugins.installed.catalog.price_history import lowest_prior_price  # noqa: PLC0415

        prior = lowest_prior_price(self)
        return MoneyType(amount=str(prior.amount), currency=str(prior.currency)) if prior else None

    @strawberry.field(
        description='True when this specific variant is discounted (compare_at_price > price). Computed per-variant so the picker can badge only the discounted editions.'
    )
    def is_on_sale(self) -> bool:
        if self.is_free or by_quote(self.product):
            return False  # free is a price, not a reduction with a was-price
        try:
            from decimal import Decimal

            own_price = self.price or (getattr(getattr(self, 'product', None), 'price', None))
            own_cap = getattr(self, 'compare_at_price', None) or getattr(
                getattr(self, 'product', None), 'compare_at_price', None
            )
            if not (own_price and own_cap):
                return False
            return Decimal(str(own_cap.amount)) > Decimal(str(own_price.amount))
        except Exception:  # noqa: BLE001
            return False

    @strawberry.field(description='Integer percent off when this variant is on sale, else 0.')
    def discount_percentage(self) -> int:
        if self.is_free or by_quote(self.product):
            return 0
        try:
            from decimal import Decimal

            own_price = self.price or (getattr(getattr(self, 'product', None), 'price', None))
            own_cap = getattr(self, 'compare_at_price', None) or getattr(
                getattr(self, 'product', None), 'compare_at_price', None
            )
            if not (own_price and own_cap):
                return 0
            p = Decimal(str(own_price.amount))
            c = Decimal(str(own_cap.amount))
            if c <= p:
                return 0
            return int((c - p) / c * 100)
        except Exception:  # noqa: BLE001
            return 0

    @strawberry.field(description='Per-variant digital file URL (overrides Product.digital_file)')
    def digital_file_url(self) -> str | None:
        f = getattr(self, 'digital_file', None)
        if f and getattr(f, 'name', ''):
            try:
                return f.url
            except Exception:  # noqa: BLE001
                return None
        return None

    @strawberry.field(
        description="Per-variant image URL. Falls back to the parent product's primary image when the variant has no image of its own, so the storefront picker always has a thumbnail."
    )
    def image_url(self) -> str | None:
        # variant.image is an FK → ProductImage. Prefer its WebP variant
        # when present (smaller), else the original.
        own = getattr(self, 'image', None)
        if own is not None:
            webp = getattr(own, 'webp_image', None)
            if webp and getattr(webp, 'name', ''):
                try:
                    return webp.url
                except Exception:  # noqa: BLE001, S110
                    pass
            base = getattr(own, 'image', None)
            if base and getattr(base, 'name', ''):
                try:
                    return base.url
                except Exception:  # noqa: BLE001, S110
                    pass
        # Fallback: parent product's primary image.
        parent = getattr(self, 'product', None)
        primary = getattr(parent, 'primary_image', None) if parent else None
        if primary is not None and getattr(primary, 'image', None):
            try:
                return primary.image.url
            except Exception:  # noqa: BLE001
                return None
        return None


@strawberry_django.type(models.Product)
class ProductType:
    id: strawberry.ID = strawberry.field(description='Unique product identifier (UUID)')
    name: str = strawberry.field(description='Product display name')
    slug: str = strawberry.field(description='URL-safe identifier for deep linking')
    sku: str = strawberry.field(description='Stock Keeping Unit for simple products')
    product_type: str = strawberry.field(description='simple, variable, digital, bundle')
    status: str = strawberry.field(description='draft, active, archived')
    short_description: str = strawberry.field(description='Short summary description')
    description: str = strawberry.field(description='Full HTML or Markdown description')
    is_featured: bool = strawberry.field(description='Whether this product is featured')
    category: CategoryType | None = strawberry.field(
        description="Primary category (hierarchical taxonomy — the product's 'shelf')"
    )
    variants: list[ProductVariantType] = strawberry.field(
        description='Available variants if variable product'
    )

    @strawberry.field(
        description="Curated Collections this product is featured in (flat merchandising sets — the 'tables' it's laid out on). Distinct from category."
    )
    def collections(self) -> list[CollectionType]:
        # Real Collection M2M (active only). Filter in PYTHON over the prefetched
        # `.all()` — `.filter()` on a prefetched relation ignores the prefetch
        # cache and re-queries per product (N+1 across a product list).
        if not hasattr(self, 'collections'):
            return []
        return [c for c in self.collections.all() if c.is_active]

    is_on_sale: bool = strawberry.field(description='Whether the product is currently on sale')
    discount_percentage: int = strawberry.field(description='Discount percentage if on sale')

    @strawberry.field(description='Average rating from reviews')
    def average_rating(self) -> float | None:
        # Prefer the queryset-level annotation (set in queries._REVIEW_ANNOTATIONS)
        # to avoid a per-card aggregate query. Falls back to the model property
        # when the annotation isn't present (e.g. single-Product lookups).
        cached = getattr(self, '_avg_rating', None)
        if cached is not None:
            return float(cached)
        prop = type(self).average_rating  # the underlying model property
        try:
            value = prop.fget(self) if hasattr(prop, 'fget') else self.average_rating
        except Exception:  # noqa: BLE001
            return None
        return float(value) if value is not None else None

    @strawberry.field(description='Number of approved reviews')
    def review_count(self) -> int:
        cached = getattr(self, '_review_count', None)
        if cached is not None:
            return int(cached)
        prop = type(self).review_count
        try:
            value = prop.fget(self) if hasattr(prop, 'fget') else self.review_count
        except Exception:  # noqa: BLE001
            return 0
        return int(value or 0)

    # Enterprise Localization
    @strawberry.field(description='JSON dict of explicit price overrides per currency')
    def localized_prices(self, info: strawberry.Info) -> strawberry.scalars.JSON:
        return {} if _price_hidden(self, info) else self.localized_prices or {}

    localized_translations: strawberry.scalars.JSON = strawberry.field(
        description='JSON dict of translated strings (name, description) per locale'
    )

    @strawberry.field(description='Primary product image')
    def primary_image(self) -> ImageType | None:
        # Iterate the prefetched cache (ordered by sort_order via Prefetch in
        # queries._PRODUCT_PREFETCH). Falling back to .filter()/.first() would
        # re-query and defeat the prefetch.
        img = None
        for candidate in self.images.all():
            if candidate.is_primary:
                img = candidate
                break
        if img is None:
            img = next(iter(self.images.all()), None)
        if not img or not img.image:
            return None
        return ImageType(
            url=img.image.url,
            alt_text=img.alt_text or self.name,
            is_primary=img.is_primary,
            sort_order=img.sort_order,
            webp_url=(img.webp_image.url if getattr(img, 'webp_image', None) else None),
        )

    @strawberry.field(description='All product images, ordered by sort_order ASC')
    def images(self) -> list[ImageType]:
        images = []
        # Consume the prefetched cache — ordering is established by the
        # Prefetch(queryset=ProductImage.objects.order_by('sort_order')) in
        # queries._PRODUCT_PREFETCH. Calling .order_by() here would re-query
        # and defeat the prefetch.
        for img in self.images.all():
            if not img.image:
                continue
            images.append(
                ImageType(
                    url=img.image.url,
                    alt_text=img.alt_text or self.name,
                    is_primary=img.is_primary,
                    sort_order=img.sort_order,
                    webp_url=(img.webp_image.url if getattr(img, 'webp_image', None) else None),
                )
            )
        return images

    @strawberry.field(description='Product tags')
    def tags(self) -> list[str]:
        return [t.name for t in self.tags.all()]

    @strawberry.field(description='Approved product reviews')
    def reviews(self) -> list['ReviewType']:
        return list(self.reviews.filter(is_approved=True))

    @strawberry.field(
        description="Display price. For Variable products with active variants returns the LOWEST variant.effective_price (so storefronts can render 'From $X' without a per-template min() reduction). For Simple / Digital / Bundle returns the parent price. Always non-null — falls back to Money(0, USD) when there is genuinely no price, and for a product sold by quote (`soldByQuote`) whose store shows no guide price."
    )
    def price(self, info: strawberry.Info) -> MoneyType:
        price = None if _price_hidden(self, info) else shopper_price(self, customer=_customer(info))
        return _money(price) if price is not None else MoneyType(amount='0', currency='USD')

    @strawberry.field(
        description='True when the product is sold by quote: it has no price, no cart takes it, and its page asks for a quote instead.'
    )
    def sold_by_quote(self) -> bool:
        return by_quote(self)

    @strawberry.field(
        description="True when the displayed price is the minimum of multiple variants — storefronts should prefix with 'From '. False for Simple / Digital products."
    )
    def price_starts_from(self) -> bool:
        if getattr(self, 'product_type', '') != 'variable':
            return False
        # Count in Python over the prefetched variants (see .price above); a
        # free download is not a price the book starts from.
        return sum(1 for v in self.variants.all() if v.is_active and not v.is_free) > 1

    @strawberry.field(
        description='True when every active edition is given away (Product.is_free): a storefront shows the product as Free rather than a price of 0. A simple or digital product also needs a price of 0 of its own.'
    )
    def is_free(self) -> bool:
        return bool(self.is_free)

    @strawberry.field(
        description='True when the basket takes something of it (Product.is_for_sale): an active edition for sale, or, with no edition, a price above 0. A product nothing prices yet shows no price and no add-to-cart button.'
    )
    def is_for_sale(self) -> bool:
        return bool(self.is_for_sale)

    @strawberry.field(
        description='The edition a product page selects first: the first active one that costs something, else the first one given away, else the first active one. Null without variants.'
    )
    def default_variant_id(self) -> strawberry.ID | None:
        active = [v for v in self.variants.all() if v.is_active]
        # An edition nothing prices is not selected first while one can be bought.
        chosen = (
            next((v for v in active if v.is_for_sale and not v.is_free), None)
            or next((v for v in active if v.is_free), None)
            or (active[0] if active else None)
        )
        return strawberry.ID(str(chosen.pk)) if chosen is not None else None

    @strawberry.field(
        description='True when the product offers no choice: it is not a variable product and its one active variant is the default one that only counts its stock. A product page shows no variant picker for it, and still sends defaultVariantId when adding to the cart.'
    )
    def has_only_default_variant(self) -> bool:
        from plugins.installed.catalog.variants import has_only_default_variant  # noqa: PLC0415

        return has_only_default_variant(self, list(self.variants.all()))

    @strawberry.field(description='Compare at price (original price before discount)')
    def compare_at_price(self, info: strawberry.Info) -> MoneyType | None:
        if not self.compare_at_price or _price_hidden(self, info):
            return None
        return MoneyType(
            amount=str(self.compare_at_price.amount), currency=str(self.compare_at_price.currency)
        )

    @strawberry.field(
        description="EU Omnibus prior price: the lowest price in the 30 days before the current reduction began. Null when the product is not on sale, is a variable product (ask each variant), or the store's price history does not reach back far enough to prove it."
    )
    def lowest_prior_price(self, info: strawberry.Info) -> MoneyType | None:
        if _price_hidden(self, info):
            return None
        from plugins.installed.catalog.price_history import lowest_prior_price  # noqa: PLC0415

        prior = lowest_prior_price(self)
        return MoneyType(amount=str(prior.amount), currency=str(prior.currency)) if prior else None

    @strawberry.field(description='Schema.org JSON-LD structured data for SEO')
    def structured_data(self) -> str:
        return _structured_data_json(self)

    @strawberry.field(
        description=(
            'Agent-readable metadata: structured returns/sizing/availability/'
            'shipping/policies. Designed for AI shopping agents (ChatGPT, MCP, A2A) '
            "so they don't have to scrape the product page."
        )
    )
    def agent_metadata(self, info: strawberry.Info) -> 'AgentProductMetadata':
        from plugins.feed_mapping import availability_to_schema
        from plugins.installed.catalog.graphql.types import AgentProductMetadata

        primary = self.primary_image
        primary_image_url = primary.image.url if primary and primary.image else ''
        # Agent feed must quote the SAME price seam as the PDP + checkout, or an
        # AI buyer is told one price and charged another (displayed≠charged).
        _priced = shown_price(self, customer=_customer(info))
        return AgentProductMetadata(
            id=str(self.id),
            sku=self.sku or '',
            name=self.name,
            currency=str(_priced.currency) if _priced else 'USD',
            price_amount=str(_priced.amount) if _priced else '0.00',
            # Stock is the inventory app's answer (the one JSON-LD and the
            # channel feeds give), never "a variant row is active".
            in_stock=availability_to_schema(self) in _BUYABLE,
            requires_shipping=bool(self.requires_shipping),
            is_digital=self.product_type == 'digital',
            primary_image_url=primary_image_url,
            category_slug=self.category.slug if self.category_id else '',
            tags=[t.name for t in self.tags.all()],
            # The storefront PDP route; `/p/<slug>` is the CMS page route.
            url_path=f'/products/{self.slug}/',
        )


@strawberry.type
class AgentProductMetadata:
    """Stable, machine-friendly view of a product for AI agents."""

    id: strawberry.ID
    sku: str
    name: str
    currency: str
    price_amount: str
    in_stock: bool
    requires_shipping: bool
    is_digital: bool
    primary_image_url: str
    category_slug: str
    tags: list[str]
    url_path: str


@strawberry.type
class ReviewCustomerType:
    full_name: str


@strawberry_django.type(models.Review)
class ReviewType:
    id: strawberry.ID
    rating: int
    title: str
    body: str
    created_at: datetime

    @strawberry.field
    def customer(self) -> ReviewCustomerType:
        return ReviewCustomerType(full_name=self.customer.full_name)
