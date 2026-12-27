"""Translation services: the rows, which content is translatable, and what a page may claim.

A `Translation` row holds one field of one object in one language. A row is
**reviewed** when a person wrote or approved its text; an AI draft is not, and a
draft is never shown to a shopper nor counted for a language.

Which content is translatable is answered by the app that owns each model through
the `TRANSLATABLE_CONTENT` filter (`translatable_specs`). A page about one such
object exists in a language only when the object has a reviewed translation there
of every registered field it fills (`content_languages`); the store's default
language always counts. A view showing the object in another language overlays the
reviewed text on the instance (`overlay_translation`), and a `pre_save` receiver
puts the original text back before any save, so a translated instance can never
write its translation into the default-language columns.

A reviewed translation that began as an AI draft keeps `is_machine_translated`
until a person changes its text, and the instance remembers which shown fields
those are (`ai_translated`), so the page can mark them (EU AI Act Art. 50).

A field is plain text, HTML, or a list kept in a JSON column: `lines` (a list of
strings, one per line) or `pairs:<a>,<b>` (a list of two-key objects, such as an
FAQ's question and answer: one entry per block, separated by a blank line, its
first line the first key and the rest the second). A translator edits a list as
that text, and a page shows it as the list again (`to_text` / `from_text`).

An object is written in the store's default language unless its spec names a
`language_field` that says otherwise (a journal article written in Serbian). It
can be translated into every other store language, and a page about it exists in
its own language always (`source_language`, `translatable_into`).
"""

from __future__ import annotations

import contextlib
import logging
import re
from collections import defaultdict

logger = logging.getLogger('morpheus.i18n')

FIELD_TEXT = 'text'
FIELD_HTML = 'html'
FIELD_LINES = 'lines'
FIELD_PAIRS = 'pairs'  # written 'pairs:<first key>,<second key>'


def pair_keys(kind: str) -> tuple[str, str] | None:
    """`('q', 'a')` for `'pairs:q,a'`; None for any other kind."""
    if not isinstance(kind, str) or not kind.startswith(FIELD_PAIRS + ':'):
        return None
    keys = [k.strip() for k in kind.split(':', 1)[1].split(',')]
    return (keys[0], keys[1]) if len(keys) == 2 and all(keys) else None


def is_list_kind(kind: str) -> bool:
    return kind == FIELD_LINES or pair_keys(kind) is not None


def _one_line(value) -> str:
    return ' '.join(str(value or '').split())


def to_text(kind: str, raw) -> str:
    """A field's stored value as a translator edits it."""
    if kind == FIELD_LINES:
        items = raw if isinstance(raw, (list, tuple)) else []
        return '\n'.join(line for line in (_one_line(i) for i in items) if line)
    keys = pair_keys(kind)
    if keys is not None:
        items = raw if isinstance(raw, (list, tuple)) else []
        blocks = []
        for item in items:
            if not isinstance(item, dict):
                continue
            first = _one_line(item.get(keys[0]))
            second = '\n'.join(
                line.strip() for line in str(item.get(keys[1]) or '').splitlines() if line.strip()
            )
            if first or second:
                blocks.append(f'{first}\n{second}'.rstrip())
        return '\n\n'.join(blocks)
    return '' if raw is None else str(raw)


def from_text(kind: str, text: str, original=None):
    """The value a page shows for `text` in a field of this kind.

    A pair keeps every other key of the original entry at the same position (an
    itinerary step's time), so only the words change.
    """
    text = (text or '').replace('\r\n', '\n')
    if kind == FIELD_LINES:
        return [line.strip() for line in text.splitlines() if line.strip()]
    keys = pair_keys(kind)
    if keys is None:
        return text
    originals = original if isinstance(original, (list, tuple)) else []
    out = []
    for i, block in enumerate(b for b in re.split(r'\n\s*\n', text) if b.strip()):
        lines = [line.strip() for line in block.strip().splitlines() if line.strip()]
        base = originals[i] if i < len(originals) and isinstance(originals[i], dict) else {}
        out.append({**base, keys[0]: lines[0], keys[1]: '\n'.join(lines[1:])})
    return out


def _ct(obj_or_model):
    from django.contrib.contenttypes.models import ContentType

    model = obj_or_model if isinstance(obj_or_model, type) else type(obj_or_model)
    return ContentType.objects.get_for_model(model)


# -- languages -----------------------------------------------------------------
def default_language() -> str:
    """The store's default language (`LANGUAGE_CODE`), as `LANGUAGES` names it."""
    from django.conf import settings

    code = (getattr(settings, 'LANGUAGE_CODE', '') or 'en').lower()
    return _configured(code) or code


def store_languages() -> list[str]:
    """Every language the store is served in: the default first.

    These come from the deployment (`MORPHEUS_LANGUAGES` → `settings.LANGUAGES`);
    nothing in the dashboard changes them.
    """
    from django.conf import settings

    codes = [code.lower() for code, _name in (getattr(settings, 'LANGUAGES', None) or [])]
    default = default_language()
    return list(dict.fromkeys([default, *codes]))


def target_languages() -> list[str]:
    """The languages content can be translated into: every store language but the default."""
    default = default_language()
    return [code for code in store_languages() if code != default]


def language_name(code: str) -> str:
    from django.conf import settings

    names = {c.lower(): str(n) for c, n in (getattr(settings, 'LANGUAGES', None) or [])}
    return names.get((code or '').lower(), code)


def _configured(code: str) -> str:
    """`code` as `LANGUAGES` writes it (`sr`, or `en` for `en-us`), else ''."""
    from django.conf import settings

    code = (code or '').lower()
    codes = [c.lower() for c, _name in (getattr(settings, 'LANGUAGES', None) or [])]
    if code in codes:
        return code
    base = code.split('-')[0]
    return next((c for c in codes if c == base or c.split('-')[0] == base), '')


def active_language() -> str:
    """The language of the page being served, as `LANGUAGES` writes it."""
    from django.utils.translation import get_language

    return _configured(get_language() or '') or default_language()


def source_language(obj) -> str:
    """The language `obj`'s own text is written in: its spec's `language_field`, else the default."""
    spec = spec_for(obj)
    field = (spec or {}).get('language_field')
    code = _configured(str(getattr(obj, field, '') or '')) if field else ''
    return code or default_language()


def translatable_into(obj) -> list[str]:
    """The languages `obj` can be translated into: the target languages but its own.

    A page written in a target language (a Serbian article) is shown in that
    language only; it is not translated back into the default.
    """
    own = source_language(obj)
    return [code for code in target_languages() if code != own]


# -- which content is translatable --------------------------------------------
def translatable_specs() -> list[dict]:
    """The registered content kinds (`TRANSLATABLE_CONTENT`), each well formed.

    A disabled app's handler is skipped by the hook bus, so its content leaves
    the registry with it.
    """
    from core.errors.context import current_request
    from core.hooks import MorpheusEvents, hook_registry

    # Once per request: a page head asks three to seven times.
    request = current_request.get()
    kept = getattr(request, '_morph_i18n_specs', None) if request is not None else None
    if kept is not None:
        return list(kept)
    try:
        value = hook_registry.filter(MorpheusEvents.TRANSLATABLE_CONTENT, [])
    except Exception:  # noqa: BLE001 — a bad answer must not break a page
        logger.warning('i18n: TRANSLATABLE_CONTENT failed', exc_info=True)
        return []
    specs: list[dict] = []
    seen: set[str] = set()
    for spec in value or []:
        if not isinstance(spec, dict):
            continue
        key, model, fields = spec.get('key'), spec.get('model'), spec.get('fields')
        if not key or key in seen or not isinstance(model, type) or not isinstance(fields, dict):
            continue
        seen.add(key)
        specs.append(spec)
    if request is not None:
        with contextlib.suppress(AttributeError):
            request._morph_i18n_specs = list(specs)
    return specs


def spec_by_key(key: str) -> dict | None:
    return next((s for s in translatable_specs() if s['key'] == key), None)


def spec_for(obj_or_model) -> dict | None:
    """The spec registered for this object's model, or None."""
    if obj_or_model is None or isinstance(obj_or_model, dict):
        return None
    model = obj_or_model if isinstance(obj_or_model, type) else type(obj_or_model)
    meta = getattr(model, '_meta', None)
    if meta is None:
        return None
    concrete = meta.concrete_model
    for spec in translatable_specs():
        if spec['model']._meta.concrete_model is concrete:
            return spec
    return None


def _max_length(model, field: str) -> int | None:
    try:
        return model._meta.get_field(field).max_length
    except Exception:  # noqa: BLE001 — a field the model does not have
        return None


def clean_value(model, field: str, kind: str, value: str) -> str:
    """A translation as it may be stored: sanitised HTML, or plain text cut to its column."""
    from django.utils.html import strip_tags

    value = (value or '').replace('\r\n', '\n').strip()
    if not value:
        return ''
    if is_list_kind(kind):
        # A list's text, each entry plain: the page builds the list from its lines.
        return to_text(kind, from_text(kind, strip_tags(value)))
    if kind == FIELD_HTML:
        from core.utils.html import sanitize_richtext

        return (sanitize_richtext(value) or '').strip()
    value = strip_tags(value).strip()
    limit = _max_length(model, field)
    if limit and len(value) > limit:
        value = value[:limit].rstrip()
    return value


# -- the object's own text ----------------------------------------------------
def source_values(obj, spec: dict | None = None) -> dict[str, str]:
    """The object's registered fields in the default language.

    Reads the originals an overlay set aside, and loads deferred fields in one
    query rather than one per field.
    """
    spec = spec or spec_for(obj)
    if spec is None:
        return {}
    originals = obj.__dict__.get('_morph_untranslated') or {}
    fields = list(spec['fields'])
    deferred = set(obj.get_deferred_fields()) if hasattr(obj, 'get_deferred_fields') else set()
    out: dict[str, str] = {}
    missing: list[str] = []
    for field in fields:
        if field in originals:
            out[field] = originals[field] or ''
        elif field in deferred:
            missing.append(field)
        else:
            out[field] = getattr(obj, field, '') or ''
    if missing and obj.pk is not None:
        row = type(obj)._base_manager.filter(pk=obj.pk).values(*missing).first() or {}
        out.update({field: row.get(field) or '' for field in missing})
    return {field: to_text(spec['fields'][field], out.get(field) or '') for field in fields}


def filled_fields(values: dict[str, str]) -> set[str]:
    return {field for field, value in values.items() if (value or '').strip()}


def reviewed_values(obj_or_objs, language: str) -> dict[str, dict[str, str]]:
    """`{pk: {field: value}}` of the reviewed, non-empty translations in `language`.

    One query for a list of objects of one model. Drafts are left out.
    """
    return {
        pk: {field: value for field, (value, _ai) in fields.items()}
        for pk, fields in _reviewed_rows(obj_or_objs, language).items()
    }


def _reviewed_rows(obj_or_objs, language: str) -> dict[str, dict[str, tuple[str, bool]]]:
    """`{pk: {field: (value, began_as_an_ai_draft)}}`, as `reviewed_values` selects them."""
    from core.i18n.models import Translation

    objs = list(obj_or_objs) if isinstance(obj_or_objs, (list, tuple, set)) else [obj_or_objs]
    objs = [o for o in objs if o is not None and getattr(o, 'pk', None) is not None]
    if not objs or not language:
        return {}
    spec = spec_for(objs[0])
    qs = Translation.objects.filter(
        content_type=_ct(objs[0]),
        object_id__in={str(o.pk) for o in objs},
        language_code=language,
        reviewed=True,
    )
    if spec is not None:
        qs = qs.filter(field__in=list(spec['fields']))
    out: dict[str, dict[str, tuple[str, bool]]] = defaultdict(dict)
    rows = qs.values_list('object_id', 'field', 'value', 'is_machine_translated')
    for object_id, field, value, machine in rows:
        if (value or '').strip():
            out[object_id][field] = (value, bool(machine))
    return dict(out)


def _applies(spec: dict, obj) -> bool:
    check = spec.get('applies')
    if not callable(check):
        return True
    try:
        return bool(check(obj))
    except Exception:  # noqa: BLE001 — unsure means the object stays in its own language
        logger.warning('i18n: applies() failed for %s', spec.get('key'), exc_info=True)
        return False


def content_languages(obj) -> set[str] | None:
    """The languages a page about `obj` exists in, or None when no app registered it.

    None also for an object its owner's `applies` leaves out (a CMS page built from
    sections). The default language always counts. Another language counts when every
    registered field the object fills has a reviewed, non-empty translation there.
    """
    spec = spec_for(obj)
    if spec is None or getattr(obj, 'pk', None) is None or not _applies(spec, obj):
        return None
    languages = {source_language(obj)}
    targets = translatable_into(obj)
    if targets:
        languages.update(_translated_into(obj, spec, targets))
    # A page shows more than this object's text (an experience: its product's too):
    # it exists only in the languages every part of it is in.
    for other in _with(spec, obj):
        theirs = content_languages(other)
        if theirs is not None:
            languages &= theirs
    return languages


def _with(spec: dict, obj) -> list:
    related = spec.get('with')
    if not callable(related):
        return []
    try:
        return [o for o in (related(obj) or []) if o is not None]
    except Exception:  # noqa: BLE001 — unsure means the page stays in its own language
        logger.warning('i18n: with() failed for %s', spec.get('key'), exc_info=True)
        return []


def _translated_into(obj, spec: dict, targets: list[str]) -> set[str]:
    """The target languages `obj` has a reviewed translation in of every field it fills."""
    needed = filled_fields(source_values(obj, spec))
    from core.i18n.models import Translation

    have: dict[str, set[str]] = defaultdict(set)
    rows = Translation.objects.filter(
        content_type=_ct(obj),
        object_id=str(obj.pk),
        language_code__in=targets,
        reviewed=True,
        field__in=list(needed) or ['-'],
    ).values_list('language_code', 'field', 'value')
    for language, field, value in rows:
        if (value or '').strip():
            have[language].add(field)
    return {lang for lang in targets if needed <= have[lang]}


# -- showing a translation ----------------------------------------------------
def overlay(obj, values: dict[str, str], language: str, *, ai_fields=()) -> None:
    """Show `values` on the in-memory instance; the originals go to `_morph_untranslated`.

    `ai_fields` names the fields among `values` whose translation began as an AI
    draft; they are remembered for `ai_translated`.
    """
    if not values:
        return
    originals = obj.__dict__.get('_morph_untranslated') or {}
    spec = spec_for(obj)
    kinds = spec['fields'] if spec is not None else {}
    source = source_values(obj, spec) if spec is not None else {}
    for field, value in values.items():
        kind = kinds.get(field, FIELD_TEXT)
        if field not in originals:
            # A list keeps its stored shape, so a save puts back exactly what was there.
            originals[field] = (
                getattr(obj, field, None)
                if is_list_kind(kind)
                else source.get(field, getattr(obj, field, ''))
            )
        shown = from_text(kind, value, originals[field]) if is_list_kind(kind) else value
        setattr(obj, field, shown)
    obj.__dict__['_morph_untranslated'] = originals
    obj.__dict__['_morph_translated'] = language
    shown_ai = set(obj.__dict__.get('_morph_ai_translated') or ())
    shown_ai.difference_update(values)
    shown_ai.update(f for f in ai_fields or () if f in values)
    obj.__dict__['_morph_ai_translated'] = shown_ai


def shown_in_translation(obj) -> set[str]:
    """The fields `obj` shows in a translation instead of its own text; empty for anything else."""
    state = getattr(obj, '__dict__', None)
    if not isinstance(state, dict) or isinstance(obj, dict):
        return set()
    return set(state.get('_morph_untranslated') or ())


def ai_translated(obj) -> list[str]:
    """The fields `obj` shows in a translation that began as an AI draft, in its spec's order.

    Empty for an object shown in its own language, a dict or None. The page that
    shows the object marks these fields as written with AI (EU AI Act Art. 50).
    """
    state = getattr(obj, '__dict__', None)
    if not isinstance(state, dict) or isinstance(obj, dict):
        return []
    fields = state.get('_morph_ai_translated') or set()
    if not fields:
        return []
    spec = spec_for(obj)
    order = list(spec['fields']) if spec is not None else []
    return [f for f in order if f in fields] + sorted(f for f in fields if f not in order)


def overlay_translation(obj_or_objs, language: str = ''):
    """Overlay the reviewed translation on each object complete in `language`.

    `language` defaults to the page's. Nothing happens in the default language, for
    an unregistered model, or for an object that is not fully translated (it is
    shown as it is). One translation query per list. Returns its argument.
    """
    language = language or active_language()
    if not obj_or_objs or language == default_language():
        return obj_or_objs
    objs = list(obj_or_objs) if isinstance(obj_or_objs, (list, tuple)) else [obj_or_objs]
    by_model: dict[type, list] = defaultdict(list)
    for obj in objs:
        if obj is not None and not isinstance(obj, dict) and spec_for(obj) is not None:
            by_model[type(obj)._meta.concrete_model].append(obj)
    for group in by_model.values():
        spec = spec_for(group[0])
        rows = _reviewed_rows(group, language)
        for obj in group:
            got = rows.get(str(obj.pk)) or {}
            if not got or not _applies(spec, obj) or source_language(obj) == language:
                continue
            source = source_values(obj, spec)
            needed = filled_fields(source)
            if not needed or not needed <= set(got):
                continue
            overlay(
                obj,
                {field: got[field][0] for field in needed},
                language,
                ai_fields=[field for field in needed if got[field][1]],
            )
    return obj_or_objs


def restore_untranslated(sender, instance, **kwargs) -> None:
    """`pre_save`, every model: put the default-language text back before a save.

    A view shows a translation on the instance it renders; a later save of that
    instance (a `PRODUCT_VIEWED` subscriber, a form in the same request) would
    otherwise write the Serbian text into the English columns.
    """
    state = getattr(instance, '__dict__', None)
    if not state or '_morph_untranslated' not in state:
        return
    originals = state.pop('_morph_untranslated') or {}
    state.pop('_morph_translated', None)
    state.pop('_morph_ai_translated', None)
    for field, value in originals.items():
        setattr(instance, field, value)


# -- writing ------------------------------------------------------------------
def set_translation(
    obj,
    field: str,
    language_code: str,
    value: str,
    *,
    machine_translated: bool = False,
    reviewed: bool = True,
):
    """Store one field's translation. A person's text is reviewed; an AI draft is not.

    A draft never replaces a reviewed translation. When an app registered the
    field, HTML is sanitised and plain text has its tags stripped and is cut to the
    source column's length.
    """
    from core.i18n.models import Translation

    ct = _ct(obj)
    field = field[:80]
    language_code = (language_code or '')[:10].lower()
    spec = spec_for(obj)
    if spec is not None and field in spec['fields']:
        value = clean_value(type(obj), field, spec['fields'][field], value)
    lookup = {
        'content_type': ct,
        'object_id': str(obj.pk),
        'field': field,
        'language_code': language_code,
    }
    if not reviewed:
        existing = Translation.objects.filter(**lookup).first()
        if existing is not None and existing.reviewed:
            return existing
    tr, _ = Translation.objects.update_or_create(
        **lookup,
        defaults={
            'value': value,
            'is_machine_translated': machine_translated,
            'reviewed': reviewed,
        },
    )
    return tr


def translation_problem(obj, field: str, language_code: str) -> str:
    """Why a translation of `field` in `language_code` would never be shown, or ''.

    For an object an app registered: the field must be one of its registered fields
    and the language one it can be translated into (not its own, not the default).
    An object its owner leaves out (`applies`: a CMS page built from sections) shows
    none of them, so nothing can be translated on it. An object no app registered
    is not checked.
    """
    spec = spec_for(obj)
    if spec is None:
        return ''
    if not _applies(spec, obj):
        return (
            'a translation here would never be shown: the page of this object is not '
            'built from these fields'
        )
    if field not in spec['fields']:
        return f'{field} is not translatable here; the fields are: {", ".join(spec["fields"])}'
    languages = translatable_into(obj)
    if (language_code or '').lower() not in languages:
        return (
            f'{language_code or "(none)"} is not a language this can be translated into; '
            f'it is written in {source_language(obj)} and can go into: '
            f'{", ".join(languages) or "nothing"}'
        )
    return ''


#: How a translator writes each kind of field.
FIELD_FORMATS = {
    FIELD_TEXT: 'Plain text.',
    FIELD_HTML: 'HTML: keep the tags of the original and translate only the words.',
    FIELD_LINES: 'One item per line.',
    FIELD_PAIRS: (
        'One entry per block, blocks separated by a blank line: the first line is the '
        '{first}, the lines below it the {second}.'
    ),
}


def field_format(kind: str) -> tuple[str, str]:
    """`(format, how to write it)` for a field kind: `('pairs', 'One entry per block …')`."""
    keys = pair_keys(kind)
    if keys is not None:
        return FIELD_PAIRS, FIELD_FORMATS[FIELD_PAIRS].format(first=keys[0], second=keys[1])
    kind = kind if kind in FIELD_FORMATS else FIELD_TEXT
    return kind, FIELD_FORMATS[kind]


def delete_translation(obj, field: str, language_code: str) -> int:
    from core.i18n.models import Translation

    deleted, _ = Translation.objects.filter(
        content_type=_ct(obj),
        object_id=str(obj.pk),
        field=field,
        language_code=(language_code or '').lower(),
    ).delete()
    return deleted


def approve_drafts(obj, language_code: str) -> int:
    """Mark the object's drafts in a language reviewed. They keep their AI provenance."""
    from django.utils import timezone

    from core.i18n.models import Translation

    return Translation.objects.filter(
        content_type=_ct(obj),
        object_id=str(obj.pk),
        language_code=(language_code or '').lower(),
        reviewed=False,
    ).update(reviewed=True, updated_at=timezone.now())


def get_translation(obj, field: str, language_code: str) -> str | None:
    """The reviewed translation of one field, or None."""
    from core.i18n.models import Translation

    if not language_code:
        return None
    row = Translation.objects.filter(
        content_type=_ct(obj),
        object_id=str(obj.pk),
        field=field,
        language_code=language_code,
        reviewed=True,
    ).first()
    return row.value if row else None


def translated(obj, field: str, language_code: str = '') -> str:
    """Return the reviewed translation if present, else the model value."""
    if language_code:
        val = get_translation(obj, field, language_code)
        if val:
            return val
    return getattr(obj, field, '') or ''


def translations_for(obj, *, language_code: str = '') -> dict[str, str]:
    """All translations for `obj`, drafts included (optionally filtered by language)."""
    from core.i18n.models import Translation

    qs = Translation.objects.filter(content_type=_ct(obj), object_id=str(obj.pk))
    if language_code:
        qs = qs.filter(language_code=language_code)
    return {f'{r.field}@{r.language_code}': r.value for r in qs}


def bulk_set_translations(
    obj, language_code: str, mapping: dict, *, machine_translated: bool = False
) -> int:
    """Set multiple reviewed field translations at once: `mapping = {field: value}`."""
    n = 0
    for field, val in (mapping or {}).items():
        if val is None or val == '':
            continue
        set_translation(obj, field, language_code, str(val), machine_translated=machine_translated)
        n += 1
    return n


# -- the work left ------------------------------------------------------------
STATUS_TRANSLATED = 'translated'
STATUS_DRAFT = 'draft'
STATUS_MISSING = 'missing'
STATUSES = (STATUS_MISSING, STATUS_DRAFT, STATUS_TRANSLATED)


def object_statuses(spec: dict, language: str) -> dict[str, str]:
    """`{pk: status}` for every object of a kind shoppers can see, in one language.

    translated: a reviewed translation of every filled field; draft: not that, but
    an AI draft waits for review; missing: neither. Two queries. A kind whose
    objects are not all covered by its fields (`applies`) keeps the others out of
    its queryset.
    """
    from core.i18n.models import Translation

    fields = list(spec['fields'])
    try:
        qs = spec['queryset']()
        if spec.get('language_field'):
            # Written in this language already: nothing to translate.
            qs = qs.exclude(**{spec['language_field']: language})
        rows = list(qs.values_list('pk', *fields))
    except Exception:  # noqa: BLE001 — an owner's queryset that fails lists nothing
        logger.warning('i18n: queryset failed for %s', spec.get('key'), exc_info=True)
        return {}
    reviewed: dict[str, set[str]] = defaultdict(set)
    drafts: dict[str, set[str]] = defaultdict(set)
    for object_id, field, is_reviewed, value in Translation.objects.filter(
        content_type=_ct(spec['model']), language_code=language, field__in=fields
    ).values_list('object_id', 'field', 'reviewed', 'value'):
        if (value or '').strip():
            (reviewed if is_reviewed else drafts)[object_id].add(field)
    out: dict[str, str] = {}
    for row in rows:
        pk = str(row[0])
        needed = {
            f for f, v in zip(fields, row[1:], strict=True) if to_text(spec['fields'][f], v).strip()
        }
        if needed <= reviewed[pk]:
            out[pk] = STATUS_TRANSLATED
        elif drafts[pk] - reviewed[pk]:
            out[pk] = STATUS_DRAFT
        else:
            out[pk] = STATUS_MISSING
    return out


def status_summary(spec: dict, language: str) -> dict:
    statuses = object_statuses(spec, language)
    counts = {status: 0 for status in STATUSES}
    for status in statuses.values():
        counts[status] += 1
    return {
        'key': spec['key'],
        'label': str(spec.get('label') or spec['key']),
        'language': language,
        'language_name': language_name(language),
        'total': len(statuses),
        **counts,
    }
