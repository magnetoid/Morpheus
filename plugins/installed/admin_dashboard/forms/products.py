"""Product + variant create/edit forms."""

# ruff: noqa: PLC0415, I001, B904, PLR5501, PLR0912, PLR0915
# Inline imports are intentional throughout — every clean_* / save
# method only imports the models it needs, keeping form import time
# low and breaking would-be circular deps between admin_dashboard ↔
# catalog. PLR0912 on save() reflects the size of the create+edit
# atomic boundary, not unrelated branches.
from __future__ import annotations

from decimal import Decimal
from typing import Any

from core.utils.site import local_input_value, parse_local_datetime
from django.utils import timezone
from django.utils.text import slugify
from morpheus.app import forms
from plugins.installed.catalog.shipping_details import FIELDS as SHIPPING_FIELDS
from plugins.installed.catalog.shipping_details import SIDES

from ._helpers import _ensure_html, _money


def _currency_of(product) -> str:
    """The currency a product's prices are kept in: its own, or the store's for a new one."""
    from django.conf import settings

    # A new Product already has its UUID pk, so `adding` is what says it is new.
    saved = product is not None and not product._state.adding
    price = product.price if saved else None
    return str(price.currency) if price is not None else settings.STORE_CURRENCY


def _clean_shipping(form, fields) -> None:
    """Read the posted size and customs fields the way every door does."""
    from plugins.installed.catalog.shipping_details import ShippingDetailError, clean

    for field in fields:
        try:
            form.cleaned_data[field] = clean(field, form.cleaned_data.get(field))
        except ShippingDetailError as exc:
            form.add_error(field, str(exc))


def _apply_shipping(form, target, fields) -> None:
    """Store the ones the form posted: a form without them leaves them alone."""
    for field in fields:
        if field in form.data:
            setattr(target, field, form.cleaned_data.get(field))


class ProductForm(forms.Form):
    """Create/edit a `catalog.Product`. Variants/images live in their own flows."""

    name = forms.CharField(max_length=300)
    # `slug` is the URL component (/products/<slug>/). Optional in
    # the form — left blank we slugify(name) at save time, matching
    # the historical create flow. When set, the form save updates the
    # row's slug in place.
    slug = forms.SlugField(max_length=300, required=False)
    sku = forms.CharField(max_length=100, required=False)
    status = forms.ChoiceField(
        choices=[
            ('draft', 'Draft'),
            ('active', 'Active'),
            ('archived', 'Archived'),
        ]
    )
    # A datetime-local value on the store's clock: when this draft goes live by itself.
    publish_at = forms.CharField(required=False)
    product_type = forms.ChoiceField(
        choices=[
            ('simple', 'Simple'),
            ('variable', 'Variable'),
            ('digital', 'Digital'),
            ('bundle', 'Bundle'),
        ],
        initial='simple',
    )
    # Variable products have a per-variant price, so the parent's `price` is
    # cosmetic — the form-level clean() lets it default to 0 when the user
    # picks Variable. `required=False` here flips the field from "always
    # required" to "validated in clean() based on product_type".
    price = forms.DecimalField(
        max_digits=14, decimal_places=2, min_value=Decimal('0'), required=False
    )
    compare_at_price = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    cost_price = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    short_description = forms.CharField(widget=forms.Textarea, required=False)
    description = forms.CharField(widget=forms.Textarea, required=False)
    category = forms.UUIDField(required=False)
    # Multi-category — Product.additional_categories M2M. The template
    # POSTs `additional_categories` as a list of UUID strings (one per
    # checked checkbox); we parse + validate in clean().
    additional_categories = forms.CharField(required=False, widget=forms.HiddenInput)
    vendor = forms.UUIDField(required=False)
    is_featured = forms.BooleanField(required=False)
    is_taxable = forms.BooleanField(required=False, initial=True)
    track_inventory = forms.BooleanField(required=False, initial=True)
    requires_shipping = forms.BooleanField(required=False, initial=True)
    weight = forms.DecimalField(
        max_digits=8,
        decimal_places=3,
        required=False,
        min_value=Decimal('0'),
    )
    weight_unit = forms.CharField(max_length=5, required=False, initial='kg')
    length = forms.CharField(required=False)
    width = forms.CharField(required=False)
    height = forms.CharField(required=False)
    size_unit = forms.CharField(required=False, initial='cm')
    origin_country = forms.CharField(required=False)
    hs_code = forms.CharField(required=False)

    # Digital products: file upload + delivery toggles. Only persisted
    # when product_type == 'digital'; the front-end hides this section
    # for non-digital products.
    digital_file = forms.FileField(required=False)
    digital_file_clear = forms.BooleanField(required=False)

    # NO SEO fields here any more. Title, description, focus keyword, canonical,
    # Open Graph, Twitter and the robots flags are edited in the SEO card the seo
    # app contributes through PRODUCT_FORM_CARDS, and stored on SeoMeta — which
    # already outranked these columns at render time, so a merchant could type a
    # meta title here and watch the storefront ignore it. The columns survive for
    # one release and are read as a fallback (seo.services.panel).
    #
    # They were `required=False` and written unconditionally in save(), so
    # leaving the fields while dropping the template block would have blanked
    # every product's SEO on the next save. The two go together, always.
    # ── SEO — extra structured data (JSON; loose-typed for flexibility) ─
    # The box is in the seo app's Structured data dialog (inside the SEO card),
    # which posts it under this name; the form keeps the validation, so a bad
    # JSON object stops the save. save() writes the column only when the box was
    # posted: with seo switched off there is no box, and an unconditional write
    # would blank every product's JSON-LD on its next save.
    structured_data = forms.CharField(
        widget=forms.Textarea,
        required=False,
        help_text='Optional JSON object merged into auto-generated JSON-LD.',
    )

    def _is_service(self) -> bool:
        return getattr(self.instance, 'product_type', '') == 'service'

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        if instance is not None and 'initial' not in kwargs:
            kwargs['initial'] = {
                'name': instance.name,
                'slug': instance.slug,
                'sku': instance.sku,
                'status': instance.status,
                'publish_at': local_input_value(instance.publish_at),
                'product_type': instance.product_type,
                'price': instance.price.amount if instance.price else None,
                'compare_at_price': (
                    instance.compare_at_price.amount if instance.compare_at_price else None
                ),
                'cost_price': (instance.cost_price.amount if instance.cost_price else None),
                # TipTap stores HTML; legacy rows from populate_descriptions
                # are Markdown — convert on read so the editor renders them.
                'short_description': _ensure_html(instance.short_description),
                'description': _ensure_html(instance.description),
                'category': instance.category_id,
                'additional_categories': ','.join(
                    str(c) for c in instance.additional_categories.values_list('pk', flat=True)
                ),
                'vendor': instance.vendor_id,
                'is_featured': instance.is_featured,
                'is_taxable': instance.is_taxable,
                'track_inventory': instance.track_inventory,
                'requires_shipping': instance.requires_shipping,
                'weight': instance.weight,
                'weight_unit': instance.weight_unit,
                **{field: getattr(instance, field) for field in SHIPPING_FIELDS},
                # SEO lives in the contributed SEO card now — see above.
            }
        super().__init__(*args, **kwargs)
        if self._is_service():
            # A booking listing's product: the booking app owns its type, so the
            # select shows it (and nothing else would be selected, posting 'simple').
            self.fields['product_type'].choices = [('service', 'Service (booked through an app)')]

    def clean_structured_data(self):
        raw = (self.cleaned_data.get('structured_data') or '').strip()
        if not raw:
            return {}
        import json

        try:
            value = json.loads(raw)
        except json.JSONDecodeError as e:
            raise forms.ValidationError(f'Not valid JSON: {e}')
        if not isinstance(value, dict):
            raise forms.ValidationError('Structured data must be a JSON object.')
        return value

    def clean_sku(self):
        sku = (self.cleaned_data.get('sku') or '').strip()
        if not sku:
            return ''
        from plugins.installed.catalog.models import Product

        qs = Product.objects.filter(sku=sku)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('Another product already uses this SKU.')
        return sku

    def clean_publish_at(self):
        """The date as UTC; None when there is none. A date that passed while the page
        was open is kept: the task is about to publish the product."""
        raw = (self.cleaned_data.get('publish_at') or '').strip()
        if not raw:
            return None
        when = parse_local_datetime(raw)
        if when is None:
            raise forms.ValidationError('Enter a date and a time.')
        stored = getattr(self.instance, 'publish_at', None)
        if when <= timezone.now() and raw != local_input_value(stored):
            raise forms.ValidationError(
                'That time has already passed. To publish now, choose Active.'
            )
        return when

    def clean_slug(self):
        slug = (self.cleaned_data.get('slug') or '').strip()
        if not slug:
            return ''
        from plugins.installed.catalog.models import Product

        qs = Product.objects.filter(slug=slug)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('That URL slug is already used by another product.')
        return slug

    def clean(self):
        """Variable products: per-variant price/weight/shipping is canonical.
        The parent product's pricing/inventory/shipping fields are hidden in
        the UI and irrelevant at the model level, so we let them slide and
        default the required `price` to 0 instead of failing validation.
        """
        cleaned = super().clean()
        _clean_shipping(self, SHIPPING_FIELDS)
        product_type = (cleaned.get('product_type') or '').strip()
        if product_type == 'variable':
            if not cleaned.get('price'):
                cleaned['price'] = Decimal('0')
        else:
            # Simple / digital / bundle still need a real price.
            if cleaned.get('price') is None:
                self.add_error('price', 'Price is required for this product type.')
        return cleaned

    def origin_countries(self):
        """The country-of-origin list, for the template."""
        from core.utils.countries import country_choices

        return country_choices('en')

    def _blank_sku(self, product) -> str:
        """The SKU of a product saved without one. The column is unique, so a second
        blank one was a server error; a product that already has the blank keeps it."""
        from plugins.installed.catalog.models import Product
        from plugins.installed.catalog.services._helpers import _unique_sku

        if not product._state.adding and Product.objects.filter(pk=product.pk, sku='').exists():
            return ''
        return _unique_sku(self.cleaned_data['name'], fallback_base=self.cleaned_data['name'])

    def save(self) -> Any:
        from plugins.installed.catalog.models import Product, Category, Vendor

        cd = self.cleaned_data
        product = self.instance or Product()
        product.name = cd['name']
        product.sku = cd['sku'] or self._blank_sku(product)
        product.status = cd['status']
        if 'publish_at' in self.data:
            # Only a draft keeps it (Product.save).
            product.publish_at = cd.get('publish_at')
        product.product_type = cd['product_type']
        # Prices stay in the product's own currency (a new one takes the store's):
        # _money() alone means USD, which re-priced every EUR product on save.
        currency = _currency_of(product)
        product.price = _money(cd['price'], currency) or product.price
        product.compare_at_price = _money(cd.get('compare_at_price'), currency)
        product.cost_price = _money(cd.get('cost_price'), currency)
        product.short_description = cd.get('short_description') or ''
        product.description = cd.get('description') or ''
        product.is_featured = bool(cd.get('is_featured'))
        product.is_taxable = bool(cd.get('is_taxable'))
        # A digital product is never stocked or shipped. This is decided here,
        # not by hidden inputs in the Digital card: the editor only HIDES the
        # cards of other types, so their controls still submit, and a trailing
        # hidden `track_inventory=""` switched stock tracking and shipping off
        # on every save of a simple or bundle product.
        # A service (a booking) is never stocked or shipped either.
        unshipped = product.product_type in ('digital', 'service')
        product.track_inventory = bool(cd.get('track_inventory')) and not unshipped
        product.requires_shipping = bool(cd.get('requires_shipping')) and not unshipped
        product.weight = cd.get('weight')
        product.weight_unit = cd.get('weight_unit') or 'kg'
        _apply_shipping(self, product, SHIPPING_FIELDS)

        # The SEO columns are NOT written here any more. They used to be
        # assigned unconditionally from cleaned_data, which meant any POST that
        # did not carry them — and after the SEO card moved into the seo app,
        # that is every POST — blanked them. They are now read-only fallbacks;
        # the SEO card writes SeoMeta via PRODUCT_FORM_SAVED.
        if hasattr(product, 'structured_data') and 'structured_data' in self.data:
            product.structured_data = cd.get('structured_data') or {}

        if cd.get('category'):
            product.category = Category.objects.filter(pk=cd['category']).first()
        else:
            product.category = None
        if cd.get('vendor'):
            product.vendor = Vendor.objects.filter(pk=cd['vendor']).first()
        else:
            product.vendor = None

        # Digital products don't ship — force the related flags off so a
        # merchant can't accidentally save a digital product as needing
        # shipping (and so tax/shipping calculation paths skip them).
        if cd['product_type'] == 'digital':
            product.requires_shipping = False
            product.weight = None
            product.weight_unit = ''

        # Digital file: upload, clear, or leave alone. Only meaningful
        # when the product is digital — otherwise we ignore it (so
        # toggling type doesn't unexpectedly drop the file).
        if hasattr(product, 'digital_file') and cd['product_type'] == 'digital':
            if cd.get('digital_file_clear'):
                if product.digital_file:
                    product.digital_file.delete(save=False)
                product.digital_file = None
            new_file = self.files.get('digital_file') if hasattr(self, 'files') else None
            if new_file:
                product.digital_file = new_file

        # Slug: explicit form value wins; on create, fall back to a
        # slugified product name. On edit with no value supplied, the
        # existing slug stays untouched (we don't auto-replace it from
        # the name, otherwise renaming a product would silently break
        # its URL and every inbound link).
        new_slug = (cd.get('slug') or '').strip()
        if new_slug:
            product.slug = new_slug
        elif not product.slug:
            product.slug = slugify(product.name)[:300] or 'product'
        product.save()

        # Multi-category — the template POSTs a comma-separated list of
        # UUIDs (one per checked checkbox). Set the M2M after save() so
        # we have a pk on create.
        raw_additional = (cd.get('additional_categories') or '').strip()
        if raw_additional:
            ids = [s.strip() for s in raw_additional.split(',') if s.strip()]
            valid = list(Category.objects.filter(pk__in=ids).values_list('pk', flat=True))
            product.additional_categories.set(valid)
        else:
            product.additional_categories.clear()

        return product


class VariantForm(forms.Form):
    """Create/edit a `catalog.ProductVariant` for a given product.

    Surfaces the six Shopify-parity fields (commit b74aaf9 +
    migration 0010_variant_shopify_parity): variant_type,
    requires_shipping, is_taxable, inventory_policy, barcode,
    digital_file.
    """

    VARIANT_TYPE_CHOICES = [
        ('physical', 'Physical — ships to a customer address'),
        ('digital', 'Digital — downloadable file'),
        ('virtual', 'Virtual — service / gift card / booking, no shipment'),
    ]
    INVENTORY_POLICY_CHOICES = [
        ('deny', 'Deny — refuse orders when out of stock'),
        ('continue', 'Continue — accept backorders'),
    ]

    name = forms.CharField(max_length=200)
    sku = forms.CharField(max_length=100)
    size = forms.CharField(max_length=50, required=False)
    short_description = forms.CharField(widget=forms.Textarea, required=False)
    description = forms.CharField(widget=forms.Textarea, required=False)
    price = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    compare_at_price = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    cost_price = forms.DecimalField(
        max_digits=14,
        decimal_places=2,
        min_value=Decimal('0'),
        required=False,
    )
    weight = forms.DecimalField(
        max_digits=8,
        decimal_places=3,
        required=False,
        min_value=Decimal('0'),
    )
    # Its own size; blank uses the product's.
    length = forms.CharField(required=False)
    width = forms.CharField(required=False)
    height = forms.CharField(required=False)
    # Shopify-parity fields.
    variant_type = forms.ChoiceField(
        choices=VARIANT_TYPE_CHOICES,
        initial='physical',
        required=False,
    )
    requires_shipping = forms.BooleanField(required=False, initial=True)
    is_taxable = forms.BooleanField(required=False, initial=True)
    inventory_policy = forms.ChoiceField(
        choices=INVENTORY_POLICY_CHOICES,
        initial='deny',
        required=False,
    )
    barcode = forms.CharField(max_length=50, required=False)
    digital_file = forms.FileField(required=False)
    digital_file_clear = forms.BooleanField(required=False)
    # Per-variant image. Uploading creates a ProductImage row on the
    # parent product and points variant.image (FK → ProductImage) at
    # it, so the storefront variant picker can show each edition's own
    # cover. Blank leaves the existing image; image_clear detaches it.
    image = forms.ImageField(required=False)
    image_clear = forms.BooleanField(required=False)

    is_active = forms.BooleanField(required=False, initial=True)
    sort_order = forms.IntegerField(required=False, min_value=0, initial=0)

    def __init__(self, *args, instance=None, product=None, **kwargs):
        self.instance = instance
        self.product = product or (instance.product if instance else None)
        if instance is not None and 'initial' not in kwargs:
            kwargs['initial'] = {
                'name': instance.name,
                'sku': instance.sku,
                'size': getattr(instance, 'size', '') or '',
                'short_description': getattr(instance, 'short_description', '') or '',
                'description': getattr(instance, 'description', '') or '',
                'price': instance.price.amount if instance.price else None,
                'compare_at_price': (
                    instance.compare_at_price.amount if instance.compare_at_price else None
                ),
                'cost_price': (instance.cost_price.amount if instance.cost_price else None),
                'weight': instance.weight,
                **{side: getattr(instance, side) for side in SIDES},
                'variant_type': getattr(instance, 'variant_type', 'physical'),
                'requires_shipping': getattr(instance, 'requires_shipping', True),
                'is_taxable': getattr(instance, 'is_taxable', True),
                'inventory_policy': getattr(instance, 'inventory_policy', 'deny'),
                'barcode': getattr(instance, 'barcode', ''),
                'is_active': instance.is_active,
                'sort_order': instance.sort_order,
            }
        super().__init__(*args, **kwargs)

    def clean_sku(self):
        sku = self.cleaned_data['sku'].strip()
        from plugins.installed.catalog.models import ProductVariant

        qs = ProductVariant.objects.filter(sku=sku)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('Another variant already uses this SKU.')
        return sku

    def clean(self):
        cleaned = super().clean()
        _clean_shipping(self, SIDES)
        vt = cleaned.get('variant_type') or 'physical'
        # Auto-flip requires_shipping based on variant_type when the
        # merchant didn't explicitly set the checkbox. Digital + virtual
        # default to no shipping; physical defaults to requires shipping.
        if 'requires_shipping' not in self.data:
            cleaned['requires_shipping'] = vt == 'physical'
        return cleaned

    def save(self) -> Any:
        from plugins.installed.catalog.models import ProductVariant

        if self.product is None:
            raise ValueError('VariantForm.save() requires a product.')

        cd = self.cleaned_data
        variant = self.instance or ProductVariant(product=self.product)
        variant.name = cd['name']
        variant.sku = cd['sku']
        variant.size = (cd.get('size') or '').strip()
        variant.short_description = (cd.get('short_description') or '').strip()
        variant.description = (cd.get('description') or '').strip()
        # A variant sells in its product's currency (one currency per cart).
        currency = _currency_of(self.product)
        variant.price = _money(cd.get('price'), currency)
        variant.compare_at_price = _money(cd.get('compare_at_price'), currency)
        variant.cost_price = _money(cd.get('cost_price'), currency)
        variant.weight = cd.get('weight')
        _apply_shipping(self, variant, SIDES)
        variant.variant_type = cd.get('variant_type') or 'physical'
        variant.requires_shipping = bool(cd.get('requires_shipping'))
        variant.is_taxable = bool(cd.get('is_taxable'))
        variant.inventory_policy = cd.get('inventory_policy') or 'deny'
        variant.barcode = (cd.get('barcode') or '').strip()
        variant.is_active = bool(cd.get('is_active'))
        variant.sort_order = cd.get('sort_order') or 0
        # FileField needs explicit save with the upload, not direct assignment.
        # The order matters: a clear+upload in one POST should land on the new
        # file, not on an empty slot. Process clear first, then upload.
        if cd.get('digital_file_clear') and variant.digital_file:
            variant.digital_file.delete(save=False)
            variant.digital_file = None
        upload = cd.get('digital_file')
        if upload:
            variant.digital_file.save(upload.name, upload, save=False)

        # Per-variant image. clear first, then a fresh upload wins. The
        # uploaded file becomes a ProductImage on the parent product
        # (is_primary=False, high sort_order so it doesn't disturb the
        # product's own gallery ordering) and variant.image points at it.
        if cd.get('image_clear'):
            variant.image = None
        img_upload = cd.get('image')
        if img_upload:
            from plugins.installed.catalog.models import ProductImage

            pi = ProductImage(
                product=self.product,
                alt_text=(variant.name or self.product.name or '')[:255],
                is_primary=False,
                sort_order=900,
            )
            pi.image.save(img_upload.name, img_upload, save=True)
            variant.image = pi

        variant.save()
        return variant
