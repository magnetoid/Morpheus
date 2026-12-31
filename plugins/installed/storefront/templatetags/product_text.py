"""A product's long text laid out: its own headings become sections, and the pictures
after the first one stand beside them in the gallery's order."""

from __future__ import annotations

from django import template
from django.utils.safestring import mark_safe

from core.utils.html import split_sections

register = template.Library()


@register.simple_tag
def description_sections(html, images=None) -> dict:
    """``{% description_sections product.description images as about %}``.

    ``about.intro`` and ``about.picture`` open the page; ``about.sections`` each hold a
    ``title``, their ``html``, a ``picture`` while there are any left, and ``questions``
    when the section is a list of questions (the first such one also has an ``anchor``).
    The first picture is the gallery's own; ``about.pictures`` are all the ones after it.
    The text was sanitised when it was saved.
    """
    found = split_sections(str(html or ''))
    ordered = sorted(
        (row for row in images or [] if isinstance(row, dict) and row.get('url')),
        key=lambda row: (row.get('sortOrder') or 0, not row.get('isPrimary')),
    )
    beside = ordered[1:]
    pictures = iter(beside)
    sections = []
    for section in found['sections']:
        questions = [
            {'title': row['title'], 'html': mark_safe(row['html'])}  # noqa: S308 — see above
            for row in section['questions']
        ]
        sections.append(
            {
                'title': section['title'],
                'html': mark_safe(section['html']),  # noqa: S308
                'after': mark_safe(section['after']),  # noqa: S308
                'questions': questions,
                'picture': None,
                'anchor': '',
            }
        )
    asked = next((section for section in sections if section['questions']), None)
    if asked is not None:
        asked['anchor'] = 'questions'
    out = {'intro': mark_safe(found['intro']), 'picture': next(pictures, None)}  # noqa: S308
    for section in sections:
        if not section['questions']:
            section['picture'] = next(pictures, None)
    return {**out, 'sections': sections, 'pictures': beside}
