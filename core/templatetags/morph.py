"""Core Morpheus template tags.

Exposes one tag — `{% storefront_blocks "slot_name" %}` — which renders
every plugin contribution registered against that slot, in priority
order. Themes use this to give plugins a place to draw on the
storefront without any plugin needing to monkey-patch templates.

Usage:

    {% load morph %}
    <main>
      ...
      {% storefront_blocks "home_below_grid" %}
      ...
    </main>
"""

# ruff: noqa: PLC0415, S308, PLR0911, I001
# - PLC0415: inline imports avoid app-registry-not-ready issues during
#   settings import + keep the templatetag module lightweight.
# - S308: mark_safe is applied to trusted, internally-rendered storefront
#   block HTML + curated markdown — never raw user input.
# - PLR0911 / I001: convert_money's branches are deliberate fallbacks;
#   import grouping inside helpers is per-function localised.
from __future__ import annotations

import logging
import re
from html import escape, unescape

from django import template
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe
from django.utils.translation import ngettext

logger = logging.getLogger('morpheus.templatetags')

register = template.Library()

_SENTENCE_END = re.compile(r'[.!?](\s|$)')
# A full stop after a lone letter is an initial ("P. C. B. Newington", "e.g."),
# not the end of a sentence: the card for Good Food read "P." alone.
_INITIAL = re.compile(r'(?:^|\W)[^\W\d_]$')


@register.filter
def first_sentence(text) -> str:
    """First sentence of `text` — up to the first . ! or ?, trimmed, capped at
    180 chars; the whole (capped) string when there's no sentence break. A full
    stop after a lone letter is an initial, not a break. Used on every theme's
    product card for a one-line pitch under the title.

    Normalises to PLAIN TEXT first: unescape entities (twice — some stored copy
    arrived pre-escaped, and `{% firstof … as %}` escapes once more) then strip
    markup, so a description holding ``<ul><li>…&#8217;s…`` renders as clean
    prose instead of literal ``&#8217;`` / ``<li>`` on the card.

    Lives in core (not book_product's book_extras, where it began) because the
    shared storefront card in every theme uses it, and a store can disable the
    book vertical — a book-plugin filter in a shared template 500s once that
    plugin is off.
    """
    s = ('' if text is None else str(text)).strip()
    if not s:
        return ''
    s = strip_tags(unescape(unescape(s))).strip()
    if not s:
        return ''
    end = None
    for m in _SENTENCE_END.finditer(s):
        if s[m.start()] == '.' and _INITIAL.search(s, 0, m.start()):
            continue
        end = m.start() + 1
        break
    out = s[:end] if end else s
    return out.strip()[:180]


def _days(value) -> int | None:
    """A whole, non-negative day count (a bool is not a number of days)."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


@register.filter
def business_days(value) -> str:
    """A delivery range like "3–7 business days" ("3 business days" when both
    ends match) from ``{'min': int, 'max': int}``; '' for anything else.

    Shipping puts it on each checkout choice and orders keeps it on the order
    (F5); both print it through this filter, so the words never differ.
    """
    if not isinstance(value, dict):
        return ''
    lo, hi = _days(value.get('min')), _days(value.get('max'))
    if lo is None or hi is None or hi < lo:
        return ''
    if lo == hi:
        return ngettext('%(n)s business day', '%(n)s business days', hi) % {'n': hi}
    # A range is plural in English whatever its last number ("0–1 business days");
    # languages that agree with the last number (sr, hr) choose by it.
    return ngettext('%(min)s–%(max)s business days', '%(min)s–%(max)s business days', hi) % {
        'min': lo,
        'max': hi,
    }


@register.simple_tag
def sold_by_quote(product) -> bool:
    """``{% sold_by_quote product as q %}``: True when the product is sold by quote, so a
    template shows "Price on request" and no cart form (core/quote_only.py)."""
    from core.quote_only import by_quote

    return by_quote(product)


@register.simple_tag
def sells_by_quote() -> bool:
    """``{% sells_by_quote as quotes_on %}``: True while the store sells anything by quote. A
    theme that offers "Request a quote" asks this first: a shop with a price on every page
    has none to give."""
    from core.quote_only import in_use

    return in_use()


@register.simple_tag
def plugin_enabled(slug: str) -> bool:
    """True when the plugin `slug` is currently active.

    Thin wrapper over ``app_registry.is_active`` so templates can gate
    a surface on a plugin without the brittle ``{% if 'x' in active_plugins
    %}`` string check. Use as a boolean::

        {% plugin_enabled "affiliates" as has_affiliates %}
        {% if has_affiliates %} ... {% endif %}

    Fail-soft: returns False if the registry can't be imported.
    """
    if not slug:
        return False
    try:
        from plugins.registry import app_registry
    except ImportError:
        return False
    return app_registry.is_active(slug)


@register.simple_tag(takes_context=True)
def storefront_blocks(context, slot: str) -> str:
    """Render every storefront block contributed for `slot`."""
    if not slot:
        return ''
    try:
        from plugins.registry import app_registry
    except ImportError:
        return ''

    blocks = app_registry.storefront_blocks_for(slot)
    if not blocks:
        return ''

    rendered_parts: list[str] = []
    # The page's flattened context already carries `request` and every context
    # processor's output. Passing `request=` here would build a fresh
    # RequestContext — re-running EVERY processor — once per block: ~50 times
    # on a product page, 80% of its server time (v0.77.0).
    base_ctx = {k: v for k, v in context.flatten().items() if k != 'block'}

    for block in blocks:
        try:
            rendered_parts.append(render_to_string(block.template, {**base_ctx, 'block': block}))
        except Exception as e:  # noqa: BLE001 — never break the page on a bad block
            logger.warning(
                'storefront_blocks: %s/%s render failed: %s',
                block.plugin,
                block.slot,
                e,
                exc_info=True,
            )
    return mark_safe(''.join(rendered_parts))


@register.simple_tag(takes_context=True)
def page_href(context, number) -> str:
    """`{% page_href page_obj.previous_page_number %}` — the link to a page of this listing.

    Keeps the listing's other parameters and names page 1 by its clean URL:
    the hand-built `?page={{ n }}` links sent every "previous" click from page 2
    through a 301 (`?page=1` redirects to the clean URL).
    """
    from core.utils.pagination import page_href as _page_href

    request = context.get('request')
    if request is None:
        return '' if str(number) in ('', '1') else f'?page={number}'
    return _page_href(request, number)


@register.simple_tag(takes_context=True)
def storefront_head(context, title: str = '', description: str = '') -> str:
    """Render the whole SEO head: title, metas, canonical, robots, OG, JSON-LD.

    A theme calls this ONCE inside `<head>` and is done::

        <head>
          <meta charset="utf-8">
          {% storefront_head %}
          ...theme css/js...
        </head>

    The optional arguments are the *fallbacks* a shell guarantees on its own —
    `{% storefront_head title=page_title description=page_blurb %}`. When the
    view or an entity supplies better values, the SEO app replaces them; when no
    subscriber answers (the seo app is disabled or absent), the fallbacks are
    what renders, so the page still has a title.

    Themes must not emit their own `<title>`/canonical/robots/OG alongside this
    tag — that is how a page ends up with two of each.
    """
    from django.utils.translation import get_language

    from core.head import build_head

    request = context.get('request')
    flat = context.flatten()
    fallback_title = title or flat.get('page_title') or flat.get('seo_title') or ''
    fallback_description = (
        description or flat.get('meta_description') or flat.get('seo_description') or ''
    )

    try:
        doc = build_head(
            path=request.get_full_path() if request is not None else '',
            language=get_language() or '',
            request=request,
            context=flat,
            title=str(fallback_title or ''),
            description=str(fallback_description or ''),
        )
    except Exception as e:  # noqa: BLE001 — a head failure must not 500 the page
        logger.error('storefront_head: build failed: %s', e, exc_info=True)
        safe_title = escape(str(fallback_title or ''))
        return mark_safe(f'<title>{safe_title}</title>' if safe_title else '')

    if request is not None:
        # Marker read by the legacy `{% seo_* %}` shims (so a half-migrated theme
        # doesn't emit both) and by the head-injection middleware (so it doesn't
        # inject a second copy into a template that already called the tag).
        request._morpheus_head_rendered = True
        # Read by the staff bar's SEO menu (`staff_bar_items`), rendered later.
        request._morpheus_head = doc
    return mark_safe(doc.render())


_STAFF_BAR_OBJECT_KEYS = ('product', 'category', 'collection', 'vendor', 'page', 'entry', 'post')


def _page_object(flat: dict):
    """The model the page is about: what it names for its head, else a usual key."""
    for key in ('seo_content_object', 'seo_object', *_STAFF_BAR_OBJECT_KEYS):
        obj = flat.get(key)
        if obj is not None and hasattr(obj, '_meta') and getattr(obj, 'pk', None):
            return obj
    return None


@register.simple_tag(takes_context=True)
def staff_bar_items(context) -> str:
    """The staff bar's "Edit this …" link and menus for the page on screen.

    Each theme's staff bar calls it once. The view may name its editor
    (`active_pdp_edit_url`, `active_edit_url` + `active_edit_label`); otherwise
    the app that owns the page's object answers STOREFRONT_STAFF_BAR, and seo adds
    its menu. Nothing renders for anyone but a signed-in staff member.
    """
    from django.utils.html import format_html, format_html_join

    from core.hooks import MorpheusEvents, hook_registry
    from core.storefront_cache import keep_private

    request = context.get('request')
    user = getattr(request, 'user', None)
    if not (user is not None and user.is_authenticated and user.is_staff):
        return ''
    keep_private(request)
    flat = context.flatten()
    items: list[dict] = []
    if flat.get('active_pdp_edit_url'):
        items.append({'kind': 'edit', 'label': 'Edit product', 'url': flat['active_pdp_edit_url']})
    elif flat.get('active_edit_url'):
        label = flat.get('active_edit_label') or 'Edit this page'
        items.append({'kind': 'edit', 'label': str(label), 'url': flat['active_edit_url']})
    try:
        items = hook_registry.filter(
            MorpheusEvents.STOREFRONT_STAFF_BAR,
            items,
            request=request,
            context=flat,
            obj=_page_object(flat),
            head=getattr(request, '_morpheus_head', None),
        )
    except Exception as e:  # noqa: BLE001 — the bar must never break the page
        logger.error('staff_bar_items: %s', e, exc_info=True)
    parts = []
    for item in items or []:
        if item.get('kind') == 'edit' and item.get('url'):
            parts.append(
                format_html(
                    '<a class="staff-bar-edit" href="{}" style="color:#ffe28a;font-weight:600">'
                    '&#9998; {}</a>',
                    item['url'],
                    item.get('label') or 'Edit this page',
                )
            )
        elif item.get('kind') == 'menu':
            good = item.get('status') == 'good'
            checks = format_html_join(
                '',
                '<li style="display:flex;gap:.45rem;padding:.15rem 0">'
                '<span style="color:{}">{}</span><span>{}</span></li>',
                (
                    ('#7bd88f', mark_safe('&#10003;'), c.get('text', ''))  # noqa: S308 — a fixed glyph
                    if c.get('ok')
                    else ('#ffb86b', '!', c.get('text', ''))
                    for c in item.get('checks') or []
                ),
            )
            links = format_html_join(
                '',
                '<a href="{}" style="display:block;color:#ffe28a;padding:.15rem 0">{}</a>',
                ((link['url'], link['label']) for link in item.get('links') or []),
            )
            parts.append(
                format_html(
                    '<details class="staff-bar-menu" style="position:relative">'
                    '<summary style="cursor:pointer;list-style:none;color:{}">{} '
                    '<span style="opacity:.8">{}</span> &#9662;</summary>'
                    '<div style="position:absolute;top:24px;left:0;z-index:101;'
                    'width:min(420px,calc(100vw - 16px));background:#1a1a1a;border:1px solid #333;border-radius:6px;'
                    'padding:.6rem .8rem;box-shadow:0 8px 24px rgba(0,0,0,.35);line-height:1.4">'
                    '<ul style="list-style:none;margin:0 0 .5rem;padding:0">{}</ul>{}</div>'
                    '</details>',
                    '#7bd88f' if good else '#ffb86b',
                    item.get('label') or '',
                    item.get('summary') or '',
                    checks,
                    links,
                )
            )
    return mark_safe(''.join(str(p) for p in parts))


_CURRENCY_SYMBOLS = {
    'USD': '$',
    'EUR': '€',
    'GBP': '£',
    'JPY': '¥',
    'AUD': 'A$',
    'CAD': 'C$',
    'NZD': 'NZ$',
    'CHF': 'CHF ',
    'CNY': '¥',
    'INR': '₹',
    'BRL': 'R$',
    'MXN': 'MX$',
    'KRW': '₩',
    'TRY': '₺',
    'RUB': '₽',
    'ZAR': 'R',
    'SEK': 'kr ',
    'NOK': 'kr ',
    'DKK': 'kr ',
    'PLN': 'zł ',
    'RSD': 'RSD ',
}


def currency_symbol(code: str) -> str:
    """The sign printed before an amount in ``code``: '$', '€', or 'RSD '."""
    code = (code or 'USD').upper()
    return _CURRENCY_SYMBOLS.get(code, f'{code} ')


@register.filter(name='money')
def money_filter(value, _arg=None):
    """Render a Money instance OR a GraphQL `{amount, currency}` dict.

    Locale-aware formatting (sprint #20): uses the request locale's
    thousands + decimal separators when available — `€19,95` in de-DE,
    `€19.95` in en-US — falling back to the previous comma-thousands /
    dot-decimal style if Babel isn't installed.

    Templates render storefront prices coming from the GraphQL layer as
    dicts; without this filter Django prints the dict literal
    (`{'amount': '17.00', 'currency': 'USD'}`).
    """
    if value in (None, ''):
        return ''
    if isinstance(value, dict):
        amount = value.get('amount') or '0'
        currency = (value.get('currency') or 'USD').upper()
    else:
        amount = getattr(value, 'amount', value)
        currency = str(getattr(value, 'currency', 'USD')).upper()
    try:
        from decimal import Decimal  # noqa: PLC0415

        amount = Decimal(str(amount))
    except Exception:  # noqa: BLE001
        return f'{_CURRENCY_SYMBOLS.get(currency, currency + " ")}{amount}'

    # Locale-aware formatting via Babel when available; gracefully
    # fall back to the previous en-US style otherwise.
    try:
        from babel.numbers import format_currency  # noqa: PLC0415
        from django.utils.translation import get_language  # noqa: PLC0415

        locale_code = (get_language() or 'en').replace('-', '_')
        return format_currency(amount, currency, locale=locale_code)
    except Exception:  # noqa: BLE001
        formatted = f'{amount:,.2f}'
        symbol = _CURRENCY_SYMBOLS.get(currency, f'{currency} ')
        return f'{symbol}{formatted}'


@register.filter(name='convert')
def convert_money(value, target_currency: str):
    """Convert a Money value to the target currency using the latest ExchangeRate.

    No-op (returns value as-is) when:
    - value isn't a Money object,
    - source and target currencies match,
    - no ExchangeRate row exists for the pair.
    """
    if not value or not target_currency:
        return value
    from djmoney.money import Money

    from core.pricing import convert

    if not isinstance(value, Money):
        return value
    try:
        converted = convert(value, (target_currency or '').upper()[:3])
    except Exception:  # noqa: BLE001
        return value
    return value if converted is None else converted


def markdown_to_html(value: str) -> str:
    """Minimal Markdown → HTML for the subset our LLM produces.

    Handles: `## H2`, `### H3`, paragraph blocks, `[text](url)` inline
    links, `**bold**` / `*italic*`. Escapes everything else; the
    template filter wraps the output in `mark_safe`. Pulled out of the
    filter so management commands can reuse the same converter.
    """
    if not value:
        return ''
    import re
    from django.utils.html import escape as _esc

    def _inline(text: str) -> str:
        """Inline transforms applied AFTER block-level HTML escaping."""

        # [text](url) → anchor. The url piece gets re-escaped so any odd
        # characters can't break out of the href attribute.
        # Only links a browser cannot run: a path on this site, http(s) or mailto.
        # The text can come from a model, and `javascript:` is an href too.
        def _link(m):
            url = m.group(2)
            if not (url.startswith('/') or re.match(r'(?i)(https?|mailto):', url)):
                return m.group(1)
            return f'<a href="{_esc(url)}">{m.group(1)}</a>'

        text = re.sub(r'\[([^\]]+)\]\(([^)\s]+)\)', _link, text)
        text = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', text)
        text = re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)', r'<em>\1</em>', text)
        return text

    # Insert blank lines around every `## ` / `### ` line so headings
    # always start their own block, even when the LLM omitted blank
    # lines between hook + heading + body (common — our prompt doesn't
    # enforce them). Then the simple block-split below works.
    norm = re.sub(r'\n(#{2,3} )', r'\n\n\1', str(value))
    norm = re.sub(r'(#{2,3} [^\n]+)\n(?!#|\n)', r'\1\n\n', norm)

    out = []
    for block in re.split(r'\n\s*\n', norm.strip()):
        b = block.strip()
        if not b:
            continue
        if b.startswith('### '):
            out.append(f'<h3>{_inline(_esc(b[4:].strip()))}</h3>')
        elif b.startswith('## '):
            out.append(f'<h2>{_inline(_esc(b[3:].strip()))}</h2>')
        else:
            esc = _esc(b).replace('\n', '<br>')
            out.append(f'<p>{_inline(esc)}</p>')
    return '\n'.join(out)


@register.filter(name='md', is_safe=True)
def markdown_safe(value):
    """Template-filter wrapper around ``markdown_to_html``."""
    return mark_safe(markdown_to_html(value))


# EU AI Act Art. 50(1) — the mandatory "you're talking to an AI" disclosure.
# The default text is a legal FLOOR that lives in core (never a togglable
# plugin), so it can't vanish when a plugin is disabled. gdpr may replace the
# wording via the AI_SURFACE_DISCLOSURE filter; a disabled gdpr falls back here.
_AI_DISCLOSURE_DEFAULT = (
    "You're chatting with an AI assistant, not a person. It can make mistakes — "
    'check important details before you rely on them.'
)


@register.simple_tag
def ai_disclosure(surface: str = '') -> str:
    """Render the Art. 50 AI-disclosure label for a conversational AI surface.

    Drop ``{% ai_disclosure surface="ai_stylist" %}`` inside any customer-facing
    AI chat template. Emits an accessible, machine-readable note; the wording is
    the core legal-floor default unless a subscriber (gdpr) overrides it through
    the ``AI_SURFACE_DISCLOSURE`` filter. Fail-soft: on any error the default
    text still renders — the disclosure must never silently disappear.
    """
    from django.utils.html import format_html

    text = _AI_DISCLOSURE_DEFAULT
    try:
        from core.hooks import MorpheusEvents, hook_registry

        filtered = hook_registry.filter(
            MorpheusEvents.AI_SURFACE_DISCLOSURE,
            value=_AI_DISCLOSURE_DEFAULT,
            surface=surface or '',
        )
        if isinstance(filtered, str) and filtered.strip():
            text = filtered.strip()
    except Exception:  # noqa: BLE001 — never let the disclosure fail to render.
        logger.debug('ai_disclosure filter failed; using default', exc_info=True)

    return format_html(
        '<p class="ai-disclosure" role="note" data-ai-disclosure data-ai-surface="{}">{}</p>',
        surface or '',
        text,
    )


@register.simple_tag
def image_frame_style() -> str:
    """CSS custom properties for the store's image frame, for either shell.

    Emits `--img-ratio` and `--img-fit` on `:root`, so a frame is written

        aspect-ratio: var(--img-ratio); object-fit: var(--img-fit);

    and the merchant's choice restyles the dashboard, the media library and
    the storefront together. Before this, six dashboard frames and every
    theme card hardcoded `2 / 3` — a book cover — so a store selling anything
    else showed square photographs letterboxed into portrait slots with no
    setting that could change it.

    `original` resolves to `auto`, which in `aspect-ratio` means "impose no
    frame"; the image then keeps the proportions it was uploaded with.
    """
    from core.images import configured_display_settings

    try:
        settings_ = configured_display_settings()
    except Exception:  # noqa: BLE001 — a style tag must never 500 a page
        logger.warning('image_frame_style: could not read image settings', exc_info=True)
        return ''
    if settings_ is None:
        # No explicit choice: emit nothing and let each surface's own fallback
        # stand, so an existing storefront is not reshaped without being asked.
        return ''
    return mark_safe(
        '<style>:root{'
        f'--img-ratio:{escape(settings_["ratio"])};'
        f'--img-fit:{escape(settings_["fit"])};'
        '}</style>'
    )


@register.simple_tag
def error_capture_attrs():
    """Attributes for the error-capture.js <script> tag.

    While detailed capture is on (core/errors/mode.py) the script also reports
    console errors, failed requests and missing images or scripts; it reads
    that from ``data-detailed`` on its own tag.
    """
    try:
        from core.errors.mode import detailed_active

        return mark_safe('data-detailed="1"') if detailed_active() else ''
    except Exception:  # noqa: BLE001 — the page renders whatever the switch says
        return ''


@register.simple_tag(takes_context=True)
def brand_icons(context, fallback: str = '') -> str:
    """The page's icon links, written once inside ``<head>``::

        {% brand_icons %}
        {% brand_icons fallback="mytheme/favicon.ico" %}

    The browser tab's icon is the one the merchant uploaded (Settings →
    General), else the store's symbol, else the theme's own (``fallback``, a
    static path), else ``/favicon.ico``. A symbol a phone can draw is also the
    home-screen icon. A theme writes no ``rel="icon"`` of its own: two of them
    compete, and the one a browser picks is not the one the merchant set.
    """
    from django.templatetags.static import static

    from core.brand import brand, mime

    if 'STORE_FAVICON_URL' in context:
        icon = context.get('STORE_FAVICON_URL') or ''
        touch = context.get('STORE_TOUCH_ICON_URL') or ''
    else:  # rendered without the store's context processor
        current = brand()
        icon, touch = current.icon_url, current.touch_icon_url
    if icon:
        kind = mime(icon)
    elif fallback:
        icon, kind = static(fallback), mime(fallback)
    else:
        # The built-in mark the storefront serves there when nothing is uploaded.
        icon, kind = '/favicon.ico', 'image/svg+xml'
    links = [f'<link rel="icon" href="{escape(icon)}"' + (f' type="{kind}"' if kind else '') + '>']
    if touch:
        links.append(f'<link rel="apple-touch-icon" href="{escape(touch)}">')
    return mark_safe('\n'.join(links))  # noqa: S308 — every value is escaped above


@register.simple_tag
def store_brand():
    """The store's brand images (``core.brand.Brand``) for a template rendered
    without a request, such as an email: ``{% store_brand as brand %}``."""
    from core.brand import brand

    return brand()


@register.simple_tag(takes_context=True)
def bot_check(context, form: str) -> str:
    """The bot-check widget for a public form of kind `form`, inside its <form>.
    Empty unless an app protects that kind (core/bot_check.py); the view checks
    the answer with `bot_check.passes(request, form)`."""
    from core.bot_check import widget

    return mark_safe(widget(context, form))


@register.simple_tag(takes_context=True)
def checkout_fields(context) -> str:
    """The extra fields the apps ask for (core/checkout_fields.py), inside a checkout
    <form>: a note, a gift message, the terms tick, an opt-in. Empty when none."""
    from core.checkout_fields import render

    try:
        return render(context)
    except Exception:  # noqa: BLE001 — never break the checkout page
        logger.exception('checkout fields: render failed')
        return ''


@register.simple_tag
def product_card_meta(product) -> dict:
    """Extra lines for a storefront product card, from the apps that own them
    (PRODUCT_CARD_META; the book app adds genre, author and formats). {} when no
    app answers — a disabled app's handler never runs."""
    try:
        from core.hooks import MorpheusEvents, hook_registry

        meta = hook_registry.filter(MorpheusEvents.PRODUCT_CARD_META, {}, product=product)
    except Exception:  # noqa: BLE001 — never break a storefront render
        return {}
    return meta if isinstance(meta, dict) else {}


@register.simple_tag(takes_context=True)
def order_line_delivery(context, item) -> dict | None:
    """How an order line is delivered when nothing ships (ORDER_LINE_DELIVERY; the
    digital_products app answers for downloads and audiobooks): a dict with state,
    state_label, kind, file_url and listen_url. None for goods, or when no app
    answers, so a page shows a download only while the app that serves it is on.
    A view that puts ``delivery_surface`` in its context (the thank-you page:
    ``'receipt'``) is told where the file is instead of being handed it."""
    try:
        from core.hooks import MorpheusEvents, hook_registry

        answer = hook_registry.filter(
            MorpheusEvents.ORDER_LINE_DELIVERY,
            None,
            order_item=item,
            surface=str(context.get('delivery_surface') or ''),
        )
    except Exception:  # noqa: BLE001 — never break an order page
        return None
    return answer if isinstance(answer, dict) else None
