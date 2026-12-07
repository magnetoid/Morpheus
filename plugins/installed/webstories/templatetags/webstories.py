"""Template tags for the Web Stories app."""

from __future__ import annotations

from django import template

register = template.Library()


@register.simple_tag
def product_web_story(product):
    """The story to show on ``product``'s page, or None.

    ``product`` is a row (a booking page) or GraphQL's dict (a product page);
    both name it by slug, so the page's view needs to know nothing about stories.
    """
    from plugins.installed.webstories.models import WebStory  # noqa: PLC0415

    slug = product.get('slug') if isinstance(product, dict) else getattr(product, 'slug', '')
    if not slug:
        return None
    story = WebStory.objects.filter(product__slug=slug, is_published=True).first()
    return story if story is not None and story.panels else None


@register.simple_tag
def webstory_embed_enabled() -> bool:
    """Settings → Storefront → Web Stories: show the story card on product pages."""
    from plugins.registry import app_registry  # noqa: PLC0415

    plugin = app_registry.get('webstories')
    if plugin is None:
        return False
    return bool(plugin.get_config_value('show_pdp_embed', True))
