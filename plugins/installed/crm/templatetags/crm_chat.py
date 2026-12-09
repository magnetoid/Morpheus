"""The storefront support chat's settings, for its template."""

from __future__ import annotations

from django import template

register = template.Library()


@register.simple_tag
def chat_require_email() -> bool:
    """Whether the chat asks for an email before the first message."""
    from plugins.installed.crm.chat_email import require_email

    # The cached setting: this renders on every shop page.
    return require_email(fresh=False)
