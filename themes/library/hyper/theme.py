"""
Hyper — a storefront for a shop that sells hyperbaric chambers and other recovery-room
equipment (light panels, PEMF, hydrogen water) by quote.

Design notes
------------
- Clinical and athletic: white and a cool grey ground, deep navy ink, one
  oxygen blue for the action a page needs, thin rules and tabular figures. The
  system sans carries everything, so no font host is called.
- Built on the shared page templates of the general-goods theme (account,
  basket, checkout, legal pages) with Hyper's colours through the same token
  names; the home, listing, product, about and contact pages are its own.
- Chambers are usually sold by quote (the quote_requests app): their cards say
  "Price on request" and the product page carries the request form. A
  chamber's specifications are its ``specs`` metafields, shown by the
  metafields app; the theme writes no figure of its own.
- The copy never makes a health claim. The facts band shows only what the
  merchant typed in the theme settings; an empty fact is not shown.
- Activate only via instance env (``MORPHEUS_ACTIVE_THEME=hyper``) or the
  dashboard's theme picker.
"""

from __future__ import annotations

from themes.base import MorpheusTheme


def _text(title: str, default: str = '') -> dict:
    return {'type': 'string', 'default': default, 'title': title}


class HyperTheme(MorpheusTheme):
    name = 'hyper'
    label = 'Hyper'
    version = '0.1.0'
    description = (
        'Hyperbaric-chamber storefront sold by quote: white, cool grey and navy with one '
        'oxygen blue, large photography, specification tables and a quote form.'
    )
    author = 'Morph Team'
    supports_plugins = ['storefront', 'catalog', 'orders', 'quote_requests', 'metafields']
    head_contract = 1
    quote_form = 'dialog'
    vendor_noun = 'Supplier'
    vendor_noun_plural = 'Suppliers'
    demo_topic = 'general_store'

    def get_design_tokens(self) -> dict:
        return {
            'colors': {
                'background': '#FFFFFF',
                'surface': '#F2F5F9',
                'surface2': '#E4EAF2',
                'foreground': '#0B1B33',
                'muted': '#4A5A70',
                'accent': '#1F6FEB',
                'accent_text': '#1558C0',
                'ok': '#1E7A46',
            },
            'fonts': {'display': 'system-ui', 'body': 'system-ui', 'mono': 'ui-monospace'},
            'radii': {'sm': '8px', 'md': '12px', 'lg': '18px', 'pill': '999px'},
            'spacing': {'xs': '4px', 'sm': '8px', 'md': '16px', 'lg': '24px', 'xl': '48px'},
        }

    def get_config_schema(self) -> dict:
        properties = {
            'tagline': _text(
                'Tagline under the logo in the footer',
                'Hyperbaric chambers, light panels, PEMF and hydrogen water equipment, priced on request.',
            ),
            'whatsapp_number': _text('WhatsApp number in the header and footer (empty hides it)'),
            'hero_headline': _text(
                'Home banner headline (the first photo)',
                'Hyperbaric chambers and recovery equipment, chosen with you.',
            ),
            'hero_subline': _text(
                'Home banner text (the first photo)',
                'Tell us where the chamber goes and how it will be used. We answer with a quote, '
                'delivery and installation.',
            ),
            'hero_image_url': _text(
                'Home banner photo behind the words (an address in the media library; '
                "empty shows the theme's own three, each with its own words)"
            ),
        }
        for n in range(1, 5):
            properties[f'fact_{n}_value'] = _text(f'Fact {n}: figure (empty hides it)')
            properties[f'fact_{n}_label'] = _text(f'Fact {n}: what the figure counts')
        return {'type': 'object', 'properties': properties}
