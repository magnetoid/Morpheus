"""Where the quote form is shown: under the price, or in a dialog (v0.230.0).

`form_display` is the merchant's choice: `inline` (the form under the price), `dialog`
(a button there, and one dialog on every page that any "Request a quote" link opens), or
`theme`, the default, which follows `MorpheusTheme.quote_form`. A theme that says nothing
keeps the form inline, as every store had it before.
"""

from __future__ import annotations

MODES = ('inline', 'dialog')


def _theme_asks() -> str:
    from themes.registry import theme_registry

    return getattr(theme_registry.active, 'quote_form', '') or 'inline'


def mode() -> str:
    from plugins.registry import app_registry

    plugin = app_registry.get('quote_requests')
    chosen = plugin.get_config_value('form_display', 'theme') if plugin else 'theme'
    if chosen == 'theme':
        chosen = _theme_asks()
    return chosen if chosen in MODES else 'inline'
