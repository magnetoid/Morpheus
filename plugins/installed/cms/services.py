"""CMS services."""
# ruff: noqa: PLC0415 — model/hook imports are lazy (load-order safe).

from __future__ import annotations

import hashlib
import html as html_lib
import logging
import re

from django.utils import timezone

from core.i18n.dates import format_day

logger = logging.getLogger('morpheus.cms')


def get_live_page(slug: str):
    """Resolve a slug to a published Page (respects publish_at)."""
    from plugins.installed.cms.models import Page

    page = Page.objects.filter(slug=slug, state='published').first()
    if page is None:
        return None
    if page.publish_at and page.publish_at > timezone.now():
        return None
    return _shown(page)


def _shown(pages):
    """Pages in the page language's reviewed translation, where they have one."""
    from plugins.installed.cms.translations import show

    return show(pages)


def _str_list(value) -> list[str]:
    """Coerce a free-form ``page.metadata`` value into a clean ``list[str]``.

    author_same_as / citations are authored as raw JSON today, so a merchant
    can plausibly write a single URL as a scalar string. Passing that scalar
    on to the JSON-LD tag would ``list()``-explode it into one entry per
    character; coerce a bare string to a one-item list and drop anything that
    isn't a string/list so the Article schema stays valid.
    """
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v]
    return []


# A journal body authored as a full HTML document repeats the title as its own
# <h1> and often a "By <name>" byline under it — both of which the template
# already renders around the body. Left in, the page ships two <h1> elements and
# the byline twice (19 live articles did). Anchored to the START of the body and
# limited to one heading, so a body that legitimately opens with prose is
# untouched.
_LEADING_H1_RE = re.compile(r'\A\s*<h1\b[^>]*>.*?</h1>\s*', re.IGNORECASE | re.DOTALL)
_LEADING_BYLINE_RE = re.compile(
    r'\A\s*<p\b[^>]*>\s*(?:<(?:strong|em|b|i)\b[^>]*>\s*)?'
    r'(?:by|autor|piše)\b.{0,80}?</p>\s*',
    re.IGNORECASE | re.DOTALL,
)


def strip_duplicate_heading(body: str) -> str:
    """Drop a leading <h1> (and the byline right under it) from a journal body.

    The heading only goes if one is actually there; the byline only goes if it
    followed that heading, so a body whose first paragraph merely starts with
    the word "by" keeps it.
    """
    if not body:
        return body or ''
    stripped = _LEADING_H1_RE.sub('', body, count=1)
    if stripped == body:
        return body
    return _LEADING_BYLINE_RE.sub('', stripped, count=1)


_H2_RE = re.compile(r'<h2\b[^>]*>(.*?)</h2>(.*?)(?=<h[1-2]\b|\Z)', re.IGNORECASE | re.DOTALL)
_H3_RE = re.compile(r'<h3\b[^>]*>(.*?)</h3>(.*?)(?=<h[1-3]\b|\Z)', re.IGNORECASE | re.DOTALL)
# A section the article itself labels an FAQ. Serbian included because
# `seed_journal_serbian` publishes the same template at /sr/.
_FAQ_HEADING_RE = re.compile(
    r'\A(?:frequently\s+asked\s+questions|faqs?|common\s+questions'
    r'|(?:naj)?česta\s+pitanja|pitanja\s+i\s+odgovori)\b',
    re.IGNORECASE,
)
_MIN_ANSWER_CHARS = 40
_MAX_ANSWER_CHARS = 700
_MIN_FAQ_PAIRS = 2


def _plain(fragment: str) -> str:
    return re.sub(r'\s+', ' ', html_lib.unescape(re.sub(r'<[^>]+>', ' ', fragment or ''))).strip()


def _pair(question: str, section: str) -> dict | None:
    """One Q&A, or None when the heading is not a question or the answer is thin."""
    if not question.endswith('?'):
        return None
    answer = _plain(section)
    if len(answer) < _MIN_ANSWER_CHARS:
        return None
    if len(answer) > _MAX_ANSWER_CHARS:
        # Cut on a sentence boundary — a mid-word truncation would publish a
        # different answer than the page shows.
        cut = answer.rfind('. ', 0, _MAX_ANSWER_CHARS)
        answer = answer[: cut + 1] if cut > _MIN_ANSWER_CHARS else answer[:_MAX_ANSWER_CHARS]
    return {'q': question, 'a': answer}


def journal_faq_pairs(body: str) -> list[dict]:
    """Q&A pairs for `FAQPage`, taken only from Q&A the article really shows.

    Two sources, in order of how certain they are:

    1. A section the article titles "Frequently Asked Questions", whose H3s are
       its questions. This is the article declaring its own FAQ, which is also
       exactly what Google asks for — the Q&A must be visible on the page in
       that form.
    2. Failing that, top-level H2s that end in '?'.

    What this deliberately does NOT do is treat every H2 section as a Q&A pair.
    That was the Sep 2026 audit's suggestion and it is the
    `seo/tests/test_offer_claims.py` mistake in another costume: "Days 1–4: Bay
    of Kotor with Kids" rendered as a `Question` asserts the page answers
    something it never asked. A page emits nothing below two pairs — one stray
    question is not an FAQ.
    """
    sections = _H2_RE.findall(body or '')
    for heading, section in sections:
        if not _FAQ_HEADING_RE.match(_plain(heading)):
            continue
        pairs = [
            pair for q, a in _H3_RE.findall(section) if (pair := _pair(_plain(q), a)) is not None
        ]
        if len(pairs) >= _MIN_FAQ_PAIRS:
            return pairs
    pairs = [pair for h, sec in sections if (pair := _pair(_plain(h), sec)) is not None]
    return pairs if len(pairs) >= _MIN_FAQ_PAIRS else []


def _default_author() -> str:
    """Fallback byline for a journal entry with no explicit author — the
    store's own name, not a hardcoded brand."""
    from core.models import StoreSettings  # noqa: PLC0415

    return f'{StoreSettings.get("store_name", "Morpheus Store")} staff'


def _reading_time(minutes: int) -> str:
    from django.utils.translation import ngettext

    return ngettext('%(n)s min read', '%(n)s min read', minutes) % {'n': minutes}


def journal_dict(page) -> dict:
    """The render/SEO dict for a journal ``Page``. Public — the storefront
    journal view builds its context from this."""
    pub = page.publish_at or page.updated_at or page.created_at
    meta = page.metadata or {}
    # Cover image for OG + Article JSON-LD: explicit metadata first, else the
    # first <img> in the (already-sanitised) body. Absolutized — OG scrapers
    # require absolute URLs.
    image = (meta.get('cover') or meta.get('image') or meta.get('og_image') or '').strip()
    if not image and page.body:
        m = re.search(r"""<img[^>]+src=["']([^"']+)["']""", page.body)
        if m:
            image = m.group(1)
    if not image and page.body:
        # A model-written post can carry its picture as markdown (v0.163.0).
        from core.text import first_markdown_image

        image = first_markdown_image(page.body)
    from morpheus.core import absolutize

    # The picture as the page names it, for the journal list's
    # {% seo_responsive_image %}, which resizes only a /media/ path (v0.203.1).
    image_path = image
    image = absolutize(image)
    author = (meta.get('author') or '').strip()
    if not author and getattr(page, 'author', None):
        author = (page.author.get_full_name() or page.author.get_username() or '').strip()
    # E-E-A-T + provenance for the Article JSON-LD. Authored via page.metadata
    # today (author_same_as / citations lists); the journal editor surfaces
    # these as fields in a follow-on. Lists degrade to [] when unset.
    author_same_as = _str_list(meta.get('author_same_as') or meta.get('author_links'))
    citations = _str_list(meta.get('citations') or meta.get('sources'))
    # Strip tags ONCE: accurate wordCount from the FULL body (the template
    # truncates the body it passes to the JSON-LD tag, which would otherwise
    # undercount long posts) + the honest ~200wpm reading time.
    body = strip_duplicate_heading(page.body or '')
    word_count = len(re.sub(r'<[^>]+>', ' ', body).split())
    read_min = max(1, round(word_count / 200))
    return {
        'id': str(page.id),
        'slug': page.slug,
        'title': page.title,
        # Visible publish date + honest reading time — e.g. "July 3, 2026 · 4 min
        # read". (The old format was "%B · %-d min read", which rendered the DAY
        # OF MONTH as a fake reading time and showed no actual date.)
        # In the page's language: strftime's month is the C locale's, English on /sr/,
        # and Django's own Serbian is Cyrillic (core.i18n.dates).
        'date_label': (f'{format_day(pub)} · {_reading_time(read_min)}' if pub else ''),
        'excerpt': page.excerpt or '',
        'body': body,
        'published_at': pub,
        'updated_at': page.updated_at,
        'image': image,
        'image_path': image_path,
        'author': author or _default_author(),
        'author_same_as': author_same_as,
        'citations': citations,
        'word_count': word_count,
        'faq_pairs': journal_faq_pairs(body),
        'is_html': True,
    }


def journal_pages(language: str = ''):
    """Live journal posts in a language, newest first — a queryset, so a listing can
    paginate it.

    A post is in a language when it is written in it, or has a reviewed translation
    there of everything it says. `language` defaults to the page's; a store with one
    language lists every post.
    """
    from plugins.installed.cms.models import Page

    posts = (
        Page.objects.filter(state='published', metadata__category='journal')
        .exclude(publish_at__gt=timezone.now())
        .order_by('-publish_at', '-created_at')
    )
    return in_language(posts, language)


def in_language(pages, language: str = ''):
    """The pages a visitor reading `language` can read: written in it, or translated."""
    from django.db.models import Q

    from core.i18n import services as i18n

    if len(i18n.store_languages()) < 2:
        return pages
    language = language or i18n.active_language()
    default = i18n.default_language()
    written = Q(language=language) | (Q(language='') if language == default else Q(pk__in=[]))
    spec = i18n.spec_by_key('cms.page')
    translated = (
        [
            pk
            for pk, s in i18n.object_statuses(spec, language).items()
            if s == i18n.STATUS_TRANSLATED
        ]
        if spec is not None and language != default
        else []
    )
    return pages.filter(written | Q(pk__in=translated))


def list_journal_entries(*, limit: int = 50, language: str = '') -> list[dict]:
    """Published CMS pages tagged with metadata.category == 'journal', in a language."""
    return [journal_dict(p) for p in _shown(list(journal_pages(language)[:limit]))]


def get_journal_page(slug: str):
    """The underlying published journal ``Page`` instance (not the dict).

    The storefront journal view renders from the ``journal_dict`` for
    display, but the SEO engine (`resolve_meta`) needs the real model
    instance as ``seo_object`` so it can load the per-page ``SeoMeta``
    override row (title/description/canonical/robots/OG) and the visual
    schema blocks (FAQ/HowTo/Event). Returns ``None`` for the seeded
    fallback entries that have no backing Page.
    """
    from plugins.installed.cms.models import Page

    page = (
        Page.objects.filter(slug=slug, state='published', metadata__category='journal')
        .exclude(publish_at__gt=timezone.now())
        .first()
    )
    return _shown(page) if page is not None else None


def journal_languages(page) -> set[str]:
    """The languages a journal post can be read in: the ones whose journal lists it."""
    from core.i18n import services as i18n

    # None: a post built from sections, which no translation covers.
    return i18n.content_languages(page) or {i18n.source_language(page)}


def link_translation(page, slug: str) -> None:
    """Say that `page` is a translation of the page at `slug` ('' = of none). Not saved here.

    Raises ValueError with a sentence for the editor. A translation stands for its
    original, and an original that becomes a translation brings its own along, so
    every page of a group names the same original.
    """
    from django.db.models import Q

    from core.i18n import services as i18n
    from plugins.installed.cms.models import Page

    slug = (slug or '').strip().strip('/').rsplit('/', 1)[-1]
    if not slug:
        page.translation_of = None
        return
    target = Page.objects.filter(slug=slug).select_related('translation_of').first()
    if target is None:
        raise ValueError(f'Translation of: there is no page with the slug "{slug}".')
    if target.pk == page.pk:
        raise ValueError('Translation of: a page cannot be a translation of itself.')
    original = target.translation_of or target
    if original.pk == page.pk:
        return  # the page is the original of that one already
    own = Page.objects.filter(translation_of_id=page.pk)
    taken = {i18n.source_language(p) for p in (page, *own)}
    group = Page.objects.filter(Q(pk=original.pk) | Q(translation_of=original))
    for other in group.exclude(pk=page.pk):
        if i18n.source_language(other) in taken:
            raise ValueError(
                f'Translation of: "{other.slug}" is written in the same language already.'
            )
    own.update(translation_of=original)
    page.translation_of = original


def linked_articles(page) -> tuple[dict[str, str], dict[str, str]]:
    """The live articles linked with `page` as translations: `(switch, alternates)`.

    `switch`: language → address, for the languages `page` cannot be read in.
    `alternates`: what hreflang names, the same on every article of the group, `page`'s
    own languages included. Each language has one address, the original's first. An
    article whose language another one covers already (the English original has a
    reviewed Serbian translation) names none, as nothing would name it back.
    """
    from django.db.models import Q

    from core.i18n import services as i18n
    from core.utils.i18n import path_in_language
    from plugins.installed.cms.models import Page

    if len(i18n.store_languages()) < 2:
        return {}, {}
    original = page.translation_of_id or page.pk
    group = list(
        Page.objects.filter(Q(pk=original) | Q(translation_of_id=original))
        .filter(state='published', metadata__category='journal')
        .exclude(publish_at__gt=timezone.now())
        .order_by('created_at')
    )
    if not any(article.pk != page.pk for article in group):
        return {}, {}
    urls: dict[str, str] = {}
    named = set()
    for article in sorted(group, key=lambda a: a.pk != original):
        if i18n.source_language(article) in urls:
            continue
        named.add(article.pk)
        for language in journal_languages(article):
            urls.setdefault(language, path_in_language(f'/journal/{article.slug}/', language))
    own = journal_languages(page)
    switch = {language: url for language, url in urls.items() if language not in own}
    return switch, urls if page.pk in named else {}


def get_journal_entry(slug: str) -> dict | None:
    """Single published journal entry by slug, or None."""
    page = get_journal_page(slug)
    return journal_dict(page) if page else None


def render_block(key: str) -> dict | None:
    from plugins.installed.cms.models import Block

    b = Block.objects.filter(key=key, is_active=True).first()
    if b is None:
        return None
    return {
        'key': b.key,
        'kind': b.kind,
        'label': b.label,
        'body': b.body,
        'image_url': b.image_url,
        'cta_label': b.cta_label,
        'cta_url': b.cta_url,
        'metadata': b.metadata,
    }


def get_menu(key: str) -> dict | None:
    from plugins.installed.cms.models import Menu

    m = Menu.objects.filter(key=key, is_active=True).first()
    if m is None:
        return None
    items = []
    for it in m.items.filter(parent__isnull=True).order_by('order'):
        items.append(
            {
                'label': it.label,
                'url': it.url,
                'kind': it.kind,
                'target': it.target,
                'icon': it.icon,
                'children': [
                    {
                        'label': c.label,
                        'url': c.url,
                        'kind': c.kind,
                        'target': c.target,
                        'icon': c.icon,
                    }
                    for c in it.children.all().order_by('order')
                ],
            }
        )
    return {'key': m.key, 'label': m.label, 'items': items}


def submit_form(*, form, payload: dict, request=None):
    """Persist a FormSubmission, fire `cms.form_submitted` hook."""
    from morpheus.core import MorpheusEvents, hook_registry
    from plugins.installed.cms.models import FormSubmission

    ip = request.META.get('REMOTE_ADDR', '') if request else ''
    ua = request.META.get('HTTP_USER_AGENT', '') if request else ''
    submission = FormSubmission.objects.create(
        form=form,
        payload={k: str(v)[:2000] for k, v in (payload or {}).items()},
        submitter_email=(payload or {}).get('email', '')[:254],
        submitter_ip_hash=hashlib.sha256(ip.encode('utf-8')).hexdigest()[:32] if ip else '',
        user_agent=ua[:300],
    )
    try:
        hook_registry.fire(MorpheusEvents.CMS_FORM_SUBMITTED, form=form, submission=submission)
    except Exception as e:  # noqa: BLE001
        logger.warning('cms: hook fire failed: %s', e)
    return submission


def duplicate_page(src, *, author=None):
    """A draft copy of a page, under an address of its own."""
    from plugins.installed.cms.models import Page

    base = f'{src.slug[:185]}-copy'
    slug, n = base, 2
    while Page.objects.filter(slug=slug).exists():
        slug, n = f'{base}-{n}', n + 1
    return Page.objects.create(
        title=f'{src.title[:190]} (copy)',
        slug=slug,
        excerpt=src.excerpt,
        body=src.body,
        language=src.language,
        layout=src.layout,
        state='draft',
        metadata=dict(src.metadata or {}),
        author=author,
    )


def forget_menus() -> None:
    """Drop the storefront's kept copy of its menus, so a change shows at once."""
    try:
        from django.core.cache import cache

        cache.delete_many(
            [f'storefront:nav_menu:{key}:v1' for key in ('header', 'mobile', 'footer')]
        )
    except Exception:  # noqa: BLE001, S110 — best effort
        pass
