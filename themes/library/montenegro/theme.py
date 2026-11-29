"""
montenegro — the Adriatic experience marketplace theme.

Design notes
------------
- Sea-tinted near-white background with deep teal-ink text.
- Deep Adriatic teal (#19726a) is the primary brand / CTA colour; a warm
  sandstone (#ee7d23) handles urgency / secondary CTAs.
- Headlines in an editorial serif (Playfair Display). Body in Inter.
- Soft, rounded cards (0.75rem) with sea-tinted shadows — an Airbnb-style
  travel marketplace feel rather than a retail grid.
- Ported from the montenegro-experience-hub "Adriatic Design System".
- Built on the Morpheus storefront views, so all data flows through
  GraphQL (`api.client.internal_graphql`) — see LAW 3.

Derived from the dot_books theme (shares its template structure + slots);
only the design tokens, typography and branding differ. Keeping the same
template paths means upstream Morpheus storefront updates keep working.
"""

from __future__ import annotations

from themes.base import MorpheusTheme


class MontenegroTheme(MorpheusTheme):
    name = 'montenegro'
    label = 'Montenegro Experience — Adriatic marketplace'
    version = '0.1.0'
    description = (
        'Premium Mediterranean travel marketplace theme. Sea-tinted paper, '
        'deep Adriatic teal, warm sandstone accent, editorial serif headlines.'
    )
    author = 'Montenegro Experience'
    supports_plugins = ['storefront', 'catalog', 'orders', 'marketplace', 'booking_marketplace']
    # The homepage loads `{% load booking_tags %}` and calls six tags that only
    # exist in the booking_marketplace vertical app. A store without that app
    # would 500 on the homepage, so the theme must refuse to activate there
    # rather than appear as a broken option in the theme picker.
    requires_plugins = ['booking_marketplace']
    # The owner's approved artwork (2026-11-26), in this folder's `brand/`. The
    # store's settings take each once (core.brand.adopt_theme_images), so the
    # logo is the store's own data: shown by every surface, and replaced or
    # removed under Settings → General like any other.
    brand_images = {
        'logo': 'brand/montenegro-experience-logo-transparent-v2.png',
        'symbol': 'brand/montenegro-experience-icon-v2.png',
        'favicon': 'brand/montenegro-experience-favicon-v2.ico',
    }
    # What was set on the live store by hand before this shipped: the first,
    # opaque draft of the logo, and the approved one as a WebP (the PNG is the
    # same drawing in the format every mail client shows).
    brand_replaces = {
        'logo': (
            '54ccea8cc3f1bf096d6780150ec0d1b5f1d98dab3ea11d2891a3dc81e544b5c3',
            '68658229e6515d8042d76e6b25c021f63a878f3b8f45c306dbe9258691d05744',
        ),
    }
    # base.html calls `{% storefront_head %}` and emits no SEO markup of its own.
    head_contract = 1
    # The marketplace's vendors, in this store's words (see MorpheusTheme).
    vendor_noun = 'Host'
    vendor_noun_plural = 'Hosts'
    demo_topic = 'travel'
    # The booking app's regions, address country and page titles follow it.
    country = 'ME'
