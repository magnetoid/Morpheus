"""What a merchant decides about one product's story: whether it shows, whether search may
list it, which pages it has and what they say. The pages themselves are still built from the
product, so a choice names a page by its ``page_key`` and outlives every rebuild."""

from __future__ import annotations

import hashlib

#: Pages with words of their own to change, and what the editor calls each.
LABELS = {
    'cover': 'Cover',
    'lead': 'Opening',
    'points': 'Key points',
    'detail': 'Detail',
    'image': 'Photo',
    'synopsis': 'Synopsis',
    'cta': 'Last page: link to the product',
}
#: A story without these is not a story.
ALWAYS = frozenset({'cover', 'cta'})
MAX_TEXT = 400


def page_key(page: dict) -> str:
    """What a page is called however often the story is rebuilt."""
    kind = page.get('kind') or ''
    if kind != 'image':
        return kind
    where = page.get('image_path') or page.get('image_url') or ''
    return f'image-{hashlib.sha256(where.encode()).hexdigest()[:10]}'


def page_text(page: dict) -> str:
    kind = page.get('kind')
    if kind == 'points':
        return '\n'.join(page.get('points') or [])
    return page.get('title' if kind == 'cover' else 'caption') or ''


def _choices(controls) -> tuple[set, dict]:
    controls = controls if isinstance(controls, dict) else {}
    return set(controls.get('hidden') or []), dict(controls.get('text') or {})


def apply_controls(pages: list[dict], controls) -> list[dict]:
    """``pages`` as the merchant wants them."""
    hidden, texts = _choices(controls)
    out = []
    for built in pages:
        page = built
        key, kind = page_key(page), page.get('kind')
        if key in hidden and kind not in ALWAYS:
            continue
        words = texts.get(key)
        if words and kind == 'points':
            page = {**page, 'points': [ln.strip() for ln in words.splitlines() if ln.strip()]}
        elif words and kind != 'cta':
            page = {**page, 'title' if kind == 'cover' else 'caption': words}
        out.append(page)
    return out


def editor_pages(product, story) -> list[dict]:
    """Every page the product's story could have, for the editor and Linda."""
    from plugins.installed.webstories.services import build_panels_for  # noqa: PLC0415

    hidden, texts = _choices(getattr(story, 'controls', None))
    return [
        {
            'key': page_key(page),
            'label': LABELS.get(page['kind'], page['kind']),
            'shown': page_key(page) not in hidden or page['kind'] in ALWAYS,
            'fixed': page['kind'] in ALWAYS,
            'editable': page['kind'] != 'cta',
            'multiline': page['kind'] != 'cover',
            'automatic': page_text(page),
            'text': texts.get(page_key(page), ''),
            'image': page.get('image_url') or '',
        }
        for page in build_panels_for(product)
    ]


def save(product, *, shown=None, in_search=None, hidden=None, texts=None):
    """Store the choices given (None leaves one as it is) and rebuild the story.

    ``hidden`` and ``texts`` are ``{page key: bool}`` and ``{page key: words}`` for the pages
    the caller names; another page's choice stays. Returns the story, or None when the
    product has none and nothing was chosen."""
    from plugins.installed.webstories.models import WebStory  # noqa: PLC0415
    from plugins.installed.webstories.services import ensure_story  # noqa: PLC0415

    story = WebStory.objects.filter(product=product).first()
    hidden_keys, words = _choices(getattr(story, 'controls', None))
    for key, hide in (hidden or {}).items():
        (hidden_keys.add if hide else hidden_keys.discard)(key)
    for key, typed in (texts or {}).items():
        text = (typed or '').strip()[:MAX_TEXT]
        words.pop(key, None)
        if text:
            words[key] = text
    controls = {'hidden': sorted(hidden_keys), 'text': words} if hidden_keys or words else None
    was = (True, True, None) if story is None else (
        story.is_published, story.in_search, story.controls or None
    )  # fmt: skip
    now = (
        was[0] if shown is None else bool(shown),
        was[1] if in_search is None else bool(in_search),
        controls,
    )
    if now == was:
        return story
    if story is None:
        story = WebStory(product=product)
    story.is_published, story.in_search, story.controls = now
    story.save()
    if product.status == 'active' and product.images.exists():
        story, _ = ensure_story(product)
    return story


def save_from_form(product, post) -> None:
    """The product editor's card; a save without the card on the page changes nothing."""
    if product is None or not post or not post.get('webstory_submitted'):
        return
    keys = [k for k in post.getlist('webstory_page') if k]
    kept = set(post.getlist('webstory_keep'))
    save(
        product,
        shown='webstory_shown' in post,
        in_search='webstory_in_search' in post,
        hidden={key: key not in kept for key in keys},
        texts={
            key: post[f'webstory_text_{key}'].replace('\r\n', '\n')
            for key in keys
            if f'webstory_text_{key}' in post
        },
    )
