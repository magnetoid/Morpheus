"""CMS template tags — `{% cms_block "key" %}` and `{% cms_menu "key" %}`."""

from __future__ import annotations

from django import template
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

register = template.Library()


def _render(context, template_name: str, extra: dict) -> str:
    """Render a fragment inside the page's own context.

    The page's flattened context already carries `request` and every context
    processor's output. Passing `request=` to render_to_string would build a fresh
    RequestContext and re-run every processor (store settings, market, cart, nav
    caches) once per fragment — the bug storefront_blocks had (v0.77.0).
    """
    return render_to_string(template_name, {**context.flatten(), **extra})


@register.simple_tag(takes_context=True)
def cms_block(context, key: str):
    from plugins.installed.cms.services import render_block

    block = render_block(key)
    if block is None:
        return ''
    try:
        return _render(context, 'cms/_block.html', {'block': block})
    except Exception:  # noqa: BLE001
        from django.utils.html import escape

        return mark_safe(escape(block.get('body', '')))  # noqa: S308


@register.simple_tag(takes_context=True)
def cms_menu(context, key: str):
    from plugins.installed.cms.services import get_menu

    menu = get_menu(key)
    if menu is None:
        return ''
    return _render(context, 'cms/_menu.html', {'menu': menu})


@register.simple_tag
def cms_page_url(slug: str) -> str:
    """The public path of the published page ``slug``, or '' while there is none.

    A theme that links a page it expects the merchant to write (Dawnchild's trade
    page) asks here, so the link appears once the page is published and never
    points at a 404 before (v0.203.1).
    """
    from plugins.installed.cms.services import get_live_page
    from plugins.installed.cms.translations import page_path

    try:
        page = get_live_page(slug)
        return page_path(page) if page is not None else ''
    except Exception:  # noqa: BLE001 — a missing link must never fail the page
        return ''


@register.simple_tag(takes_context=True)
def cms_form(context, key: str):
    from plugins.installed.cms.models import Form

    form = Form.objects.filter(key=key, is_active=True).first()
    if form is None:
        return ''
    return _render(context, 'cms/_form.html', {'form': form})


@register.simple_tag(takes_context=True)
def render_page_sections(context, page):
    """Render every visible PageSection on a page, in sort order.

    Returns the merged HTML so the calling template can drop the result
    inline. If the page has no sections (or sections aren't installed),
    returns an empty string and the caller falls through to legacy
    `page.body` rendering.
    """
    from themes.sections import section_registry

    try:
        rows = list(page.sections.filter(is_visible=True).order_by('sort_order', 'created_at'))
    except Exception:  # noqa: BLE001 — page may not have a sections related manager
        return ''
    if not rows:
        return ''
    out: list[str] = []
    for row in rows:
        section = section_registry.get(row.section_id)
        if section is None:
            # Stale section_id — render a tiny placeholder in DEBUG only.
            from django.conf import settings as dj_settings

            if dj_settings.DEBUG:
                out.append(
                    f'<!-- missing section "{row.section_id}" -->\n'
                    f'<div style="padding:1rem; background:#fde7e9; color:#b3261e; '
                    f'font-family:monospace; font-size:.85rem;">'
                    f'Missing section: <code>{row.section_id}</code></div>'
                )
            continue
        try:
            ctx = section.render_context(page=page, settings=row.settings or {})
            out.append(_render(context, section.template, ctx))
        except Exception as exc:  # noqa: BLE001 — never break the page on one bad section
            from django.conf import settings as dj_settings

            if dj_settings.DEBUG:
                out.append(
                    f'<!-- section "{row.section_id}" failed: {exc} -->\n'
                    f'<div style="padding:1rem; background:#fde7e9; color:#b3261e;">'
                    f'Section render error: {exc}</div>'
                )
    return mark_safe(''.join(out))  # noqa: S308
