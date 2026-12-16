"""Meta resolution + structured-data envelopes + autofill.

``resolve_meta`` is the canonical entry point — merges per-object
``SeoMeta`` overrides with native model SEO fields and caller-supplied
fallbacks. ``autofill_meta_for`` writes sensible defaults onto a fresh
``SeoMeta`` row the first time an object gets one.
"""

# ruff: noqa: PLC0415, UP037, SIM105, S110
# Inline imports avoid circular deps with seo.models / contenttypes;
# guarded try/except keeps meta resolution alive during boot + tests.

from __future__ import annotations

import re
from typing import Any

from django.conf import settings

from core.text import clip

from ._helpers import ResolvedMeta, site_settings, strip_html


def _store_default_social_image() -> str:
    """URL of the core-wide default social image (Settings → General → Default
    images), or '' if unset. The last OG-image fallback before per-object cover.
    """
    try:
        from core.models import StoreSettings

        img = StoreSettings.get('default_social_image')
        return img.url if img else ''
    except Exception:
        return ''


def brand_name(settings_row=None) -> str:
    """The merchant's brand for title suffixes — the SAME resolution the
    ``seo_title`` tag uses, so object pages (autofilled titles) and template
    pages agree: SiteSeoSettings.organization_name → core.StoreSettings.store_name
    → settings.STORE_NAME. Fixes products reading 'Morpheus Store' while the rest
    of the site reads the configured brand.

    ``settings_row`` lets a caller that has already loaded the settings pass
    them in. `resolve_meta` does, which takes a page render from four settings
    queries down to one.
    """
    try:
        row = settings_row if settings_row is not None else site_settings()
        name = (getattr(row, 'organization_name', '') or '').strip()
        if name:
            return name
    except Exception:  # noqa: BLE001
        pass
    try:
        from core.models import StoreSettings

        store = StoreSettings.objects.first()
        name = (getattr(store, 'store_name', '') or '').strip()
        if name:
            return name
    except Exception:  # noqa: BLE001
        pass
    return getattr(settings, 'STORE_NAME', '') or ''


def format_document_title(page_title: str, *, category: str = '', settings_row=None) -> str:
    """Build the branded ``<title>`` the way Yoast/RankMath do: apply the
    SEO settings ``title_template`` ({title}/{site_name}/{category}) to the
    page name, using ``brand_name()`` for {site_name}.

    Fallback chain: SEO settings title_template → ``{title} — {site_name}``;
    {site_name} → SEO org name → store name → STORE_NAME. Idempotent (won't
    double-append the brand) and clamps to ``title_max_length`` (default 60).
    """
    page_title = (page_title or '').strip()
    brand = brand_name(settings_row).strip()
    # Don't double-brand a title that already carries the suffix, however it was
    # written: copy a model wrote ends "…Magic|dot books" on a store whose brand
    # reads "Dot Books." (v0.163.0).
    if brand:
        page_title = _without_brand_suffix(page_title, brand)

    template_str = '{title} — {site_name}'
    max_len = 60
    try:
        s = settings_row if settings_row is not None else site_settings()
        template_str = (getattr(s, 'title_template', '') or template_str).strip()
        cap = int(getattr(s, 'title_max_length', 0) or 0)
        if cap > 0:
            max_len = cap
    except Exception:  # noqa: BLE001 — never crash a render over SEO formatting
        pass

    if not page_title:
        return (brand or 'Untitled')[:max_len]
    if not brand or page_title == brand:
        return _clamp_on_word(page_title, max_len)
    try:
        out = template_str.format(
            title=page_title, site_name=brand, category=category or ''
        ).strip()
    except (KeyError, IndexError, ValueError):
        out = f'{page_title} — {brand}'
    if len(out) <= max_len:
        return out
    # Over the cap: drop the brand whole rather than slicing through it (or
    # the page title itself, mid-word) — a title cut inside a word reads as
    # broken in every tab and SERP.
    if len(page_title) <= max_len:
        return page_title
    return _clamp_on_word(page_title, max_len)


# What a title's parts are joined with: "Post — Journal", "Genre | Shop".
_TITLE_SEPARATORS = (' — ', ' – ', '—', '–', '|', ' - ', ' · ')
_TITLE_TAIL = ' —–|-·:,;'


def _brand_key(text: str) -> str:
    return ' '.join(re.sub(r'[\W_]+', ' ', (text or '').casefold()).split())


def _without_brand_suffix(title: str, brand: str) -> str:
    """``title`` without a trailing brand, in any case and punctuation, after any
    separator, with or without the spaces around it."""
    key = _brand_key(brand)
    for sep in _TITLE_SEPARATORS:
        head, found, tail = title.rpartition(sep)
        if key and found and head.strip() and _brand_key(tail) == key:
            return head.rstrip(_TITLE_TAIL)
    return title


def _clamp_on_word(text: str, max_len: int) -> str:
    """Clamp ``text`` to ``max_len`` without cutting inside a word.

    A title made of parts ("A long post — Journal") drops its last parts whole
    first, while at least half the room stays used ("Dune - <a long subtitle>"
    keeps words of its subtitle rather than shrink to "Dune"), and a cut never
    ends on a separator: the journal's long titles read "Borrowed Time: …
    Examples —" in every tab until v0.163.0.
    """
    if len(text) <= max_len:
        return text
    head = text
    while len(head) > max_len:
        cut = max(head.rfind(sep) for sep in _TITLE_SEPARATORS)
        if cut < max_len // 2:
            break
        head = head[:cut].rstrip(_TITLE_TAIL)
    if len(head) <= max_len:
        return head
    idx = head.rfind(' ', 0, max_len + 1)
    return (head[:idx] if idx > 0 else head[:max_len]).rstrip(_TITLE_TAIL)


def _template_layer(
    page_kind: str, obj, meta, autofilled: bool, native, title: str, description: str
) -> tuple[str, str]:
    """The SeoTemplate layer: fills what the merchant left empty (or, in `all`
    mode, deliberately overrides). An AUTOFILLED SeoMeta value is a platform
    guess, not a merchant decision — autofill_meta_for mints one for EVERY
    product, seeded with its name — so for `empty_only` purposes a guess counts
    as empty: the merchant's pattern beats the platform's guess, and if the
    pattern declines, the guess stands. Fail-soft: a broken pattern returns
    the inputs untouched (inside apply_templates)."""
    from plugins.installed.seo.services.templating import apply_templates

    def _is_guess(field: str, native_name: str) -> bool:
        own = (getattr(meta, field, '') or '') if meta else ''
        return bool(autofilled and own and not native(native_name))

    t_in = '' if _is_guess('title', 'meta_title') else title
    d_in = '' if _is_guess('description', 'meta_description') else description
    t_out, d_out = apply_templates(page_kind, obj, t_in, d_in)
    return (t_out or title), (d_out or description)


def _translated_fields(obj) -> set[str] | None:
    """The fields shown in a translation on `obj`, or None when it is shown as stored."""
    state = (
        getattr(obj, '__dict__', None) if obj is not None and not isinstance(obj, dict) else None
    )
    if not state or not state.get('_morph_translated'):
        return None
    return set(state.get('_morph_untranslated') or ())


def resolve_meta(
    *,
    obj: Any | None = None,
    fallback_title: str = '',
    fallback_description: str = '',
    fallback_image: str = '',
    canonical_url: str = '',
    og_type: str = 'website',
    page_kind: str = '',
    last_resort_image: str = '',
) -> ResolvedMeta:
    """Merge per-object SeoMeta + native model SEO fields + fallbacks.

    Priority order (highest first):
      1. SeoMeta row (generic-FK overrides — admin can set anything)
      2. Native model SEO fields (Product.og_title, focus_keyword, …)
      3. Matching SeoTemplate pattern (only when the caller names `page_kind`
         — the head builder does; panels/previews resolve without templates)
      4. Provided fallbacks (whatever the caller passed)

    An ``all``-mode template deliberately inverts 1–2 for its field: that mode
    exists to re-brand values typed before the pattern did.
    """
    from plugins.installed.seo.models import SeoMeta

    meta = SeoMeta.for_obj(obj) if obj is not None else None

    def native(name: str, default: str = '') -> str:
        # Pull a SEO field directly off the model instance, dict-safe.
        if obj is None:
            return default
        if isinstance(obj, dict):
            return str(obj.get(name) or default)
        return str(getattr(obj, name, '') or default)

    # An AUTOFILLED value is a guess the platform made, not a decision anybody
    # took: `autofill_meta_for` writes SeoMeta.title from the product's name on
    # creation. Because the row then outranked the native column, a merchant
    # who typed a meta title into the product form watched the storefront keep
    # showing the plain product name — their edit stored, resolved, and
    # discarded, with nothing to show for it. A value the merchant actually
    # typed beats one we invented, whichever table it happens to live in.
    autofilled = bool(meta and getattr(meta, 'auto_filled', False))

    # An object shown in its reviewed translation (core.i18n): the SeoMeta row, the
    # title patterns and the untranslated social columns are all in the default
    # language, so the page is named by the object's own translated fields, else by
    # the page's (translated) copy.
    def stored(field: str, native_name: str, fallback: str = '', *, text: bool = False) -> str:
        if text and (translated := _translated_fields(obj)) is not None:
            return native(native_name) if native_name in translated else ''
        own = (getattr(meta, field, '') or '') if meta else ''
        native_value = native(native_name)
        if autofilled and native_value:
            return native_value
        return own or native_value or fallback

    title = stored('title', 'meta_title', text=True).strip()
    description = strip_html(stored('description', 'meta_description', text=True))
    if page_kind and _translated_fields(obj) is None:
        title, description = _template_layer(
            page_kind, obj, meta, autofilled, native, title, description
        )
    title = (title or fallback_title).strip()
    description = strip_html(description or fallback_description)
    # Expand {name}/{author}/{isbn13}/… field + metafield tokens the merchant
    # typed into the title/description (no-op when there are none).
    try:
        from plugins.installed.seo.services.tokens import expand_tokens

        title = expand_tokens(title, obj)
        description = expand_tokens(description, obj)
    except Exception:  # noqa: BLE001 — never break meta resolution over tokens
        pass
    from morpheus.core import absolutize

    site = site_settings()
    # Absolutize here — one chokepoint — so the OG/Twitter tags AND the
    # JSON-LD image both get the absolute URL scrapers require.
    og_image = absolutize(
        (
            (meta.og_image if meta and meta.og_image else '')
            or fallback_image
            or (site.default_og_image or '')
            or _store_default_social_image()
            or last_resort_image
        ).strip()
    )
    canonical = stored('canonical_url', 'canonical_url', canonical_url).strip()

    # Robots: SeoMeta wins; else use the model's noindex/nofollow flags.
    if meta:
        robots = meta.robots
    else:
        flags = []
        flags.append(
            'noindex'
            if (
                obj is not None
                and (
                    obj.get('noindex') if isinstance(obj, dict) else getattr(obj, 'noindex', False)
                )
            )
            else 'index'
        )
        flags.append(
            'nofollow'
            if (
                obj is not None
                and (
                    obj.get('nofollow')
                    if isinstance(obj, dict)
                    else getattr(obj, 'nofollow', False)
                )
            )
            else 'follow'
        )
        robots = ', '.join(flags)

    # The focus keyword is INTERNAL — it feeds the panel's checks and the SEO
    # score. It is deliberately not emitted as `<meta name="keywords">` any
    # more: engines have ignored that tag since 2009, and the panel that writes
    # this field is labelled "internal", so publishing it was leaking the
    # merchant's own notes onto the page.
    keywords = stored('focus_keyword', 'focus_keyword') or (
        meta.keywords if meta and meta.keywords else ''
    )
    twitter_card = (
        (meta.twitter_card if meta else '') or native('twitter_card') or 'summary_large_image'
    )
    og_title = stored('og_title', 'og_title', text=True)
    og_description = strip_html(stored('og_description', 'og_description', text=True))
    twitter_title = stored('twitter_title', 'twitter_title', text=True)
    twitter_description = strip_html(
        stored('twitter_description', 'twitter_description', text=True)
    )
    type_ = meta.og_type if meta and meta.og_type else og_type

    structured = _structured_data_for(obj, title=title, description=description, image=og_image)
    # Merge native model structured_data (Product.structured_data) → SeoMeta (most specific wins).
    if obj is not None and not isinstance(obj, dict):
        native_sd = getattr(obj, 'structured_data', None)
        if isinstance(native_sd, dict) and native_sd:
            structured = {**structured, **native_sd}
    if meta and meta.structured_data:
        structured = {**structured, **meta.structured_data}

    # The document <title> applies the settings title_template (page name +
    # brand) for object pages; brand-as-fallback pages (homepage/static) keep
    # whatever title the template chose, so we never render "brand — brand".
    document_title = format_document_title(title, settings_row=site) if obj is not None else title

    return ResolvedMeta(
        title=title,
        document_title=document_title,
        description=description,
        og_title=og_title,
        og_description=og_description,
        og_image=og_image,
        og_type=type_,
        twitter_card=twitter_card,
        twitter_title=twitter_title,
        twitter_description=twitter_description,
        canonical_url=canonical,
        robots=robots,
        keywords=keywords,
        robots_extra=(meta.robots_extra or {}) if meta else {},
        # Site identity resolved once here — to_html must not query per render.
        site_name=brand_name(site),
        twitter_site=(getattr(site, 'twitter_handle', '') or '').strip(),
        structured_data=structured,
    )


def _structured_data_for(obj: Any, *, title: str, description: str, image: str) -> dict:
    """Generate sensible JSON-LD for known model types. Empty dict if unknown.

    No Organization fallback here — the head graph carries the canonical
    Organization node (`schema/graph.py`), so emitting
    a stripped-down second one (only `name`) would just duplicate every
    page's <head> with two `@type: Organization` scripts.
    """
    if obj is None:
        return {}
    cls_name = type(obj).__name__
    if cls_name == 'Product':
        # No Product block here by design: the PDP emits the single canonical
        # Product node through the head graph → `product_jsonld()`
        # (gallery images, brand, Book subtype, offer with shipping/return/
        # aggregateRating). Emitting a stripped-down second Product here just
        # duplicated every PDP's <head> with two `@type: Product` scripts —
        # and this one had an empty price + relative image, which invalidated
        # the rich result. SeoMeta.structured_data overrides still merge in
        # below, so a merchant can still hand-author additions.
        return {}
    if cls_name in ('Category', 'Collection'):
        return {
            '@context': 'https://schema.org',
            '@type': 'CollectionPage',
            'name': title or getattr(obj, 'name', ''),
            'description': description or strip_html(getattr(obj, 'description', '')),
        }
    if cls_name == 'Page':
        # Journal posts already carry a BlogPosting in the head graph
        # (`schema/graph.py:_article_nodes`), so returning a WebPage here would
        # duplicate the node — only give NON-journal single pages a default
        # WebPage so they stop shipping bare Organization/WebSite graphs.
        page_meta = getattr(obj, 'metadata', None) or {}
        if page_meta.get('category') == 'journal':
            return {}
        return {
            '@context': 'https://schema.org',
            '@type': 'WebPage',
            'name': title or getattr(obj, 'title', ''),
            'description': description or strip_html(getattr(obj, 'excerpt', '')),
        }
    return {}


def autofill_meta_for(obj: Any) -> 'SeoMeta | None':  # noqa: F821
    """If the merchant left meta fields blank, fill them with sensible defaults
    derived from the host model. The AI plugin can override this later."""
    from django.contrib.contenttypes.models import ContentType

    from plugins.installed.seo.models import SeoMeta

    ct = ContentType.objects.get_for_model(type(obj))
    meta, _ = SeoMeta.objects.get_or_create(content_type=ct, object_id=str(obj.pk))

    if not meta.title:
        # Store the clean page name only — the brand suffix is applied at render
        # by format_document_title() (settings title_template), Yoast-style.
        # A product's name may be longer than this column: Postgres refuses the rest.
        meta.title = clip((getattr(obj, 'name', '') or '').strip(), 200)
    if not meta.description:
        desc = getattr(obj, 'short_description', '') or getattr(obj, 'description', '')
        meta.description = (desc or '')[:300]
    if not meta.og_image:
        primary = getattr(obj, 'primary_image', None)
        if primary and getattr(primary, 'image', None):
            try:
                meta.og_image = primary.image.url
            except Exception:  # noqa: BLE001 — image may not have a URL on disk
                pass
    if not meta.auto_filled:
        meta.auto_filled = True
    meta.save()
    return meta
