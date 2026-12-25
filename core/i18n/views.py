"""The language switcher's endpoint (`/i18n/setlang/`)."""

from __future__ import annotations

from urllib.parse import urlsplit

from django.utils import translation
from django.views.i18n import set_language as django_set_language


def set_language(request):
    """Django's view, reading `next` in the language its prefix names.

    Django finds the page behind `next` with the request's own language. This endpoint
    has no prefix, so that is always the default one, where `/sr/journal/` resolves to
    nothing: the switcher sent every visitor on a Serbian page back to the same page.

    A page that is not in every language says which it is in (`next_languages`) and where
    a visitor choosing another goes: `next_in_<code>` where that language has a page of
    its own for the same thing, else `next_otherwise`, a path of the default language.
    """
    only_in = request.POST.get('next_languages', '').split()
    otherwise = request.POST.get('next_otherwise', '')
    language = request.POST.get('language', '').lower()
    if only_in and otherwise and language not in only_in:
        request.POST = request.POST.copy()
        request.POST['next'] = request.POST.get(f'next_in_{language}') or otherwise
    page = request.POST.get('next') or request.headers.get('referer', '')
    try:
        language = translation.get_language_from_path(urlsplit(page).path)
    except ValueError:  # not a url; Django's view refuses it below
        language = None
    if not language:
        return django_set_language(request)
    with translation.override(language):
        return django_set_language(request)
