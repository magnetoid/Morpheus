"""The SEO menu in the shop's staff bar: is the page on screen in good shape for search?

It reads the head the page just rendered (`core.head.HeadDocument`, kept on the
request by `{% storefront_head %}`), so it judges what a crawler gets, never a
column that may not be shown. The lengths are the site audit's
(`services/site_audit.py`), so the menu and the audit never disagree.
"""

from __future__ import annotations

import json
from urllib.parse import quote, urlparse

from core.i18n_links import split_language_prefix
from plugins.installed.seo.services.site_audit import DESC_MAX, DESC_MIN, TITLE_MAX, TITLE_MIN

# The pages the SEO inspector can open by their address (seo/views.py:seo_inspector).
_INSPECTABLE = ('/products/', '/category/', '/collection/', '/journal/')


def _types(head) -> list[str]:
    """The @types of the page's structured data."""
    found: list[str] = []
    for entry in getattr(head, '_entries', {}).values():
        if entry.section != 'jsonld':
            continue
        try:
            data = json.loads(entry.content)
        except ValueError:
            continue
        nodes = data.get('@graph', [data]) if isinstance(data, dict) else data
        for node in nodes if isinstance(nodes, list) else []:
            kind = node.get('@type') if isinstance(node, dict) else None
            for name in kind if isinstance(kind, list) else [kind]:
                if name and name not in found:
                    found.append(str(name))
    return found


def _length(value: str, name: str, low: int, high: int) -> dict:
    if not value:
        return {'ok': False, 'text': f'No {name.lower()}'}
    if not low <= len(value) <= high:
        return {'ok': False, 'text': f'{name} is {len(value)} characters (best {low}–{high})'}
    return {'ok': True, 'text': f'{name}, {len(value)} characters'}


def _canonical(canonical: str, path: str) -> dict:
    if not canonical:
        return {'ok': False, 'text': 'No canonical address'}
    named = urlparse(canonical).path
    # A language copy of an untranslated object names the original on purpose
    # (core/i18n/services.py), so /sr/x/ naming /x/ is right.
    own = {(path or '/').rstrip('/'), split_language_prefix(path or '/')[1].rstrip('/')}
    if named.rstrip('/') not in own:
        return {'ok': False, 'text': f'Canonical names another page: {named}'}
    return {'ok': True, 'text': 'Canonical names this page'}


def checks(head, path: str) -> list[dict]:
    """One line per thing a search engine reads from this page's head."""
    noindex = 'noindex' in head.meta_content('robots').lower()
    out = [
        _length((head.title or '').strip(), 'Title', TITLE_MIN, TITLE_MAX),
        _length(head.meta_content('description').strip(), 'Description', DESC_MIN, DESC_MAX),
        {
            'ok': not noindex,
            'text': 'Hidden from search (noindex)' if noindex else 'Search engines may index it',
        },
    ]
    canonical = head.link_href('canonical')
    # A noindex page names a canonical only when it is that page (seo/head/builder.py).
    if canonical or not noindex:
        out.append(_canonical(canonical, path))
    types = _types(head)
    if types:
        out.append({'ok': True, 'text': 'Structured data: ' + ', '.join(types[:5])})
    elif not noindex:
        out.append({'ok': False, 'text': 'No structured data'})
    share = bool(head.meta_content('og:image'))
    out.append({'ok': share, 'text': 'Share image set' if share else 'No share image'})
    return out


def on_staff_bar(value, request=None, obj=None, head=None, **kwargs):
    """STOREFRONT_STAFF_BAR: the SEO menu for the page on screen."""
    if head is None or request is None:
        return value
    path = request.path
    lines = checks(head, path)
    issues = sum(1 for line in lines if not line['ok'])
    links = []
    edit = next((i for i in value or [] if i.get('kind') == 'edit'), None)
    if edit:
        links.append({'label': 'Edit its title and description', 'url': edit['url']})
    # The inspector reads the first segment as the kind of page, so a /sr/ prefix goes.
    own_path = split_language_prefix(path)[1]
    if own_path.startswith(_INSPECTABLE):
        links.append(
            {'label': 'Inspect this page', 'url': f'/dashboard/seo/inspect/?slug={quote(own_path)}'}
        )
    if obj is not None and getattr(obj, 'pk', None):
        meta = obj._meta
        links.append(
            {
                'label': 'Structured data editor',
                'url': f'/dashboard/seo/schema/{meta.app_label}/{meta.model_name}/{obj.pk}/',
            }
        )
    links.append({'label': 'SEO overview', 'url': '/dashboard/seo/'})
    menu = {
        'kind': 'menu',
        'label': 'SEO',
        'status': 'good' if not issues else 'issues',
        'summary': 'Good' if not issues else f'{issues} to fix',
        'checks': lines,
        'links': links,
    }
    return [*(value or []), menu]
