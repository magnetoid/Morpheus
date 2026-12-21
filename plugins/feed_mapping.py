"""Shared RSS ``g:``-feed field resolver for the ad/commerce channel plugins.

Every catalog channel (Google, Meta, Pinterest, Snapchat, TikTok, Microsoft)
ingests the same product-feed vocabulary: availability, condition, price
``9.00 USD``, ``item_group_id`` for variants, GTIN/MPN identifiers, custom
labels. Before this module each channel plugin carried its own ~200-line
copy of the resolver (~96% identical — the six copies drifted only in the
metafield namespace, logger name, and a handful of channel fields), so every
feed fix had to be made six times.

Channels instantiate :class:`FeedMapper` with their metafield namespace and
bind ``map_product`` / ``expand_variants`` from it; a channel with extra
fields (google_shopping, meta_commerce) subclasses and overrides the
extension points (`availability_in/out`, :meth:`channel_fields`).

This lives at the ``plugins`` package root (like ``plugins/context_processors``)
because it is shared *plugin infrastructure*: putting it in one channel would
couple siblings to that channel; it is not core-worthy because it exists only
for feed channels.
"""

from __future__ import annotations

import contextlib
import logging

from django.utils.html import strip_tags

_GTIN_CODES = ('isbn', 'gtin13', 'gtin12', 'gtin14')
_CUSTOM_LABELS = tuple(f'custom_label_{i}' for i in range(5))


def _abs(url: str) -> str:
    from core.utils.site import site_base_url  # noqa: PLC0415

    if not url:
        return ''
    if url.startswith(('http://', 'https://')):
        return url
    return site_base_url().rstrip('/') + '/' + url.lstrip('/')


# schema.org's ItemAvailability vocabulary, keyed by the product/variant status
# a merchant actually sets. It lives HERE, next to the feed vocabulary, because
# the number one way a store loses a rich result is a page whose JSON-LD says
# InStock while its Merchant Center feed says out of stock — Google reconciles
# the two and distrusts the mismatch. One source, both consumers.
SCHEMA_AVAILABILITY = {
    'in_stock': 'https://schema.org/InStock',
    'out_of_stock': 'https://schema.org/OutOfStock',
    'preorder': 'https://schema.org/PreOrder',
    'backorder': 'https://schema.org/BackOrder',
    'discontinued': 'https://schema.org/Discontinued',
    'sold_out': 'https://schema.org/SoldOut',
    'limited': 'https://schema.org/LimitedAvailability',
}


def _product_brand(product) -> str:
    from plugins.installed.catalog.brand import product_brand  # noqa: PLC0415

    return product_brand(product)


def _availability_from_inventory(product) -> str:
    """The inventory app's answer, or '' when it is not installed / cannot tell.

    A dict cannot be queried, but it usually carries the id of the row it came
    from, so the payload a page rendered can still get a real answer.
    """
    try:
        from plugins.registry import app_registry

        if not app_registry.is_active('inventory'):
            return ''
        from plugins.installed.inventory.services import product_availability

        if isinstance(product, dict):
            pk = product.get('id') or product.get('pk')
            if not pk:
                return ''
            from plugins.installed.catalog.models import Product

            product = Product.objects.filter(pk=pk).only('id', 'status').first()
        return product_availability(product)
    except Exception:  # noqa: BLE001 — availability must never break a feed
        return ''


def availability_to_schema(product) -> str:
    """A product (model or GraphQL dict) → a schema.org availability URL.

    Falls back to InStock: an active product with no inventory app installed is
    purchasable, and omitting `availability` costs the merchant-listing rich
    result outright.
    """
    status = ''
    if isinstance(product, dict):
        status = str(product.get('availability') or product.get('stock_status') or '')
    else:
        status = str(getattr(product, 'stock_status', '') or '')
        if not status and getattr(product, 'status', '') == 'archived':
            status = 'discontinued'
        if not status:
            in_stock = getattr(product, 'is_in_stock', None)
            if in_stock is not None and not callable(in_stock):
                status = 'in_stock' if in_stock else 'out_of_stock'
    if not status:
        # Ask the app that actually holds the stock. `stock_status` and
        # `is_in_stock` above are read off catalog.Product, which has NEITHER —
        # so every product fell through to the in-stock default and every feed,
        # Open Graph tag and JSON-LD offer said "in stock" for the whole
        # catalogue, sold-out items included.
        status = _availability_from_inventory(product)
    normalised = status.strip().lower().replace(' ', '_').replace('-', '_')
    if normalised.startswith('https://schema.org/'):
        return status
    return SCHEMA_AVAILABILITY.get(normalised, SCHEMA_AVAILABILITY['in_stock'])


class FeedMapper:
    """Product → flat feed-item dict, parameterized by channel."""

    # Channel availability vocabulary (Google uses underscores).
    availability_in = 'in stock'
    availability_out = 'out of stock'

    def __init__(self, namespace: str, *, logger_name: str = ''):
        self.namespace = namespace
        self.logger = logging.getLogger(logger_name or f'morpheus.{namespace}')

    # ── Extension point ─────────────────────────────────────────────────
    def channel_fields(self, item: dict, *, product, over, book, gtin, mpn, settings) -> None:
        """Channel-specific attributes, added after identifiers and before
        custom labels. Default: the per-product google_product_category
        override every channel understands."""
        if over.get('google_product_category'):
            item['google_product_category'] = over['google_product_category']

    # ── Shared internals ────────────────────────────────────────────────
    @staticmethod
    def prefetch(products) -> list:
        """Load what mapping a batch of products reads per product: their photos,
        variants, one-to-one extras and custom fields. Pass the queryset; returns
        the products."""
        # A product's one-to-one extras (an app's details, such as a book's) joined in:
        # a reverse one-to-one that is missing is not remembered, so each read of a
        # product that is no book asked the database again, twice per product here.
        extras = [r.name for r in products.model._meta.related_objects if r.one_to_one]
        products = list(products.select_related(*extras).prefetch_related('images', 'variants'))
        for product in products:
            product._one_to_one_joined = True  # readers may trust these joined values
        try:
            from plugins.installed.metafields.models import Metafield  # noqa: PLC0415

            Metafield.objects.prefetch(products)
        except Exception as exc:  # noqa: BLE001 — without the metafields app each product asks on its own
            logging.getLogger(__name__).debug('feed: custom fields not prefetched (%s)', exc)
        return products

    def _overrides(self, product) -> dict:
        try:
            from plugins.installed.metafields.models import Metafield  # noqa: PLC0415

            raw = Metafield.objects.for_obj(product, ns=self.namespace) or {}
        except Exception:  # noqa: BLE001
            return {}
        return {k.split('.', 1)[-1]: v for k, v in raw.items()}

    def _identifiers(self, product) -> tuple[str, str]:
        try:
            from plugins.installed.metafields.identifiers import (  # noqa: PLC0415
                product_identifiers,
            )

            codes = product_identifiers(product)
        except Exception:  # noqa: BLE001
            return '', ''
        by = {c.get('jsonld'): c.get('value') for c in codes if c.get('value')}
        gtin = ''
        for code in _GTIN_CODES:
            if by.get(code):
                gtin = str(by[code]).replace('-', '').strip()
                break
        return gtin, (str(by['mpn']).strip() if by.get('mpn') else '')

    def _availability_for(self, filter_kwargs: dict, *, include_oos: bool) -> str | None:
        avail = self.availability_in
        try:
            from django.db.models import F, Sum  # noqa: PLC0415

            from plugins.installed.inventory.models import StockLevel  # noqa: PLC0415

            qty = StockLevel.objects.filter(**filter_kwargs).aggregate(
                q=Sum(F('quantity') - F('reserved_quantity'))
            )['q']
            if qty is not None and qty <= 0:
                avail = self.availability_out
        except Exception:  # noqa: BLE001 — no inventory plugin → assume available
            avail = self.availability_in
        if avail == self.availability_out and not include_oos:
            return None
        return avail

    @staticmethod
    def _money(m) -> str:
        """Money → '9.00 USD' (the channels' shared price format)."""
        if m is None:
            return ''
        try:
            return f'{m.amount:.2f} {m.currency}'
        except Exception:  # noqa: BLE001
            return ''

    @staticmethod
    def _primary_image_link(product) -> str:
        img = getattr(product, 'primary_image', None)
        if img is not None and getattr(img, 'image', None):
            with contextlib.suppress(Exception):
                return _abs(img.image.url)
        return ''

    def _price_pair(self, product) -> tuple[str, str]:
        """(price, sale_price) strings; on-sale shows compare_at as regular."""
        base_price = getattr(product, 'display_price', None) or getattr(product, 'price', None)
        if getattr(product, 'is_on_sale', False):
            return self._money(getattr(product, 'compare_at_price', None)), self._money(base_price)
        return self._money(base_price), ''

    # ── Public API ──────────────────────────────────────────────────────
    def map_product(self, product, settings) -> dict | None:
        """Flat ``{attr: value}`` feed item, or None when the product is
        excluded / missing a hard-required attribute (image, price)."""
        over = self._overrides(product)
        if str(over.get('excluded', '')).lower() in ('1', 'true', 'yes'):
            return None
        if getattr(product, 'is_free', False):
            # Every edition is a free download: channels refuse a price of 0,
            # and the product's own price would be a false claim.
            return None

        image_link = self._primary_image_link(product)
        if not image_link:
            return None

        price, sale_price = self._price_pair(product)
        if not price:
            return None

        availability = self._availability_for(
            {'variant__product': product}, include_oos=settings.include_out_of_stock
        )
        if availability is None:
            return None

        book = {}
        try:
            from plugins.installed.book_product.compat import book_attrs  # noqa: PLC0415

            book = book_attrs(product) or {}
        except Exception:  # noqa: BLE001
            book = {}

        gtin, mpn = self._identifiers(product)
        # A per-product feed override first, then catalog's one brand source
        # (a book's publisher, else the store's default brand); none → omitted.
        brand = over.get('brand') or _product_brand(product)
        condition = over.get('condition') or settings.default_condition or 'new'

        item: dict = {
            'id': (getattr(product, 'sku', '') or str(product.pk)).strip(),
            'title': (product.name or '')[:150],
            'description': strip_tags(getattr(product, 'description', '') or '')[:5000].strip()
            or (product.name or ''),
            'link': _abs(f'/products/{product.slug}/'),
            'image_link': image_link,
            'availability': availability,
            'price': price,
            'condition': condition,
        }
        if sale_price:
            item['sale_price'] = sale_price
        if brand:
            item['brand'] = brand
        if gtin:
            item['gtin'] = gtin
        if mpn:
            item['mpn'] = mpn
        self.channel_fields(
            item, product=product, over=over, book=book, gtin=gtin, mpn=mpn, settings=settings
        )
        for label in _CUSTOM_LABELS:
            if over.get(label):
                item[label] = str(over[label])[:100]
        return item

    def expand_variants(self, product, base_item: dict, settings) -> list[dict] | None:
        """Variable product with ≥2 active variants → one item per variant
        sharing ``item_group_id`` = the product id. None otherwise."""
        if getattr(product, 'product_type', '') != 'variable':
            return None
        try:
            variants = list(product.variants.filter(is_active=True))
        except Exception:  # noqa: BLE001
            return None
        if len(variants) < 2:
            return None
        # A free download is not listed: shopping channels refuse a price of 0,
        # and the book's own price would be a false claim. The paid editions
        # keep their own items (and ids).
        variants = [v for v in variants if not getattr(v, 'is_free', False)]

        items: list[dict] = []
        for v in variants:
            vi = dict(base_item)
            vi['item_group_id'] = base_item['id']
            vi['id'] = (getattr(v, 'sku', '') or '').strip() or f'{base_item["id"]}-{v.pk}'

            # 0 on a variant that ships means "the product's price", as a
            # missing one does (ProductVariant.effective_price).
            vprice = getattr(v, 'price', None) or None
            vcompare = getattr(v, 'compare_at_price', None)
            if vcompare and vprice and vcompare > vprice:
                vi['price'] = self._money(vcompare)
                vi['sale_price'] = self._money(vprice)
            else:
                p = self._money(vprice)
                if p:
                    vi['price'] = p
                vi.pop('sale_price', None)
            if not vi.get('price'):
                continue

            suffix = (getattr(v, 'name', '') or getattr(v, 'size', '') or '').strip()
            if suffix and suffix.lower() not in (base_item.get('title') or '').lower():
                vi['title'] = f'{base_item["title"]} — {suffix}'[:150]

            barcode = (getattr(v, 'barcode', '') or '').replace('-', '').strip()
            if barcode:
                vi['gtin'] = barcode
                # The variant now has a manufacturer identifier — clear any
                # channel flag inherited from an identifier-less base item.
                vi.pop('identifier_exists', None)

            vimg = getattr(v, 'image', None)
            if vimg is not None and getattr(vimg, 'image', None):
                with contextlib.suppress(Exception):
                    vi['image_link'] = _abs(vimg.image.url)

            av = self._availability_for({'variant': v}, include_oos=settings.include_out_of_stock)
            if av is None:
                continue
            vi['availability'] = av
            items.append(vi)

        return items or None
