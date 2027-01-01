"""Store-settings forms (Settings → General / Notifications)."""

from __future__ import annotations

import contextlib
import re

from morpheus.app import forms

from ._helpers import DashboardFormMixin

_URL_TYPES = (
    ('product', 'Product / shop item URL', '/products/{slug}/'),
    ('category', 'Category URL', '/category/{slug}/'),
    ('booking', 'Experience / booking URL', '/bookings/{slug}/'),
    ('place', 'Place / destination URL', '/places/{slug}/'),
    ('hotel', 'Hotel URL', '/hotels/{slug}/'),
    ('event', 'Event URL', '/events/{slug}/'),
    ('journal', 'Journal / blog post URL', '/journal/{slug}/'),
    ('vendor', 'Vendor / host profile URL', '/vendors/{slug}/'),
    ('cms_page', 'CMS page URL', '/p/{slug}/'),
)
PERMALINK_TYPES = tuple(k for k, _, _ in _URL_TYPES)
PERMALINK_DEFAULTS = {k: d for k, _, d in _URL_TYPES}
_PERMALINK_HELP = (
    'Local path template with exactly one {slug} placeholder. Must start and '
    'end with "/". Query strings, fragments and full URLs are rejected so '
    'canonical tags, the sitemap and hreflang stay valid.'
)
_TOKEN_RE = re.compile(r'\{([a-z_]+)\}')

# Common storefront languages for the core-language picker. Code is ISO 639-1;
# the core language is served unprefixed, other enabled languages get a /xx/
# URL prefix (see docs/plans/full-localization-2026-06.md).
CORE_LANGUAGE_CHOICES = [
    ('en', 'English'),
    ('fr', 'French — Français'),
    ('de', 'German — Deutsch'),
    ('es', 'Spanish — Español'),
    ('it', 'Italian — Italiano'),
    ('pt', 'Portuguese — Português'),
    ('nl', 'Dutch — Nederlands'),
    ('sr', 'Serbian — Српски'),
    ('ru', 'Russian — Русский'),
    ('pl', 'Polish — Polski'),
    ('tr', 'Turkish — Türkçe'),
    ('ar', 'Arabic — العربية'),
    ('zh-hans', 'Chinese (Simplified) — 简体中文'),
    ('ja', 'Japanese — 日本語'),
]


class BrandImageField(forms.FileField):
    """One of the store's brand images (core/brand.py): a raster image or a
    plain SVG, checked by the rule every door to those images shares."""

    #: What the uploader says under the tile (its own note lists photo formats).
    uploader_note = 'PNG, SVG, WebP or JPEG, up to 2 MB. Saved with the form.'
    max_mb = 2
    #: Shown whole on light paper, not cropped to the tile.
    uploader_mark = True

    def __init__(self, *, kind: str, **kwargs):
        self.kind = kind
        kwargs.setdefault('required', False)
        super().__init__(**kwargs)

    def clean(self, data, initial=None):
        value = super().clean(data, initial)
        # False is the uploader's X; an unchanged field hands back what it held.
        if value and value is not initial:
            from core.brand import BrandImageError, check_upload

            try:
                check_upload(self.kind, value)
            except BrandImageError as refused:
                raise forms.ValidationError(str(refused)) from None
        return value


#: The General form's file fields; each is saved, kept or removed the same way.
_GENERAL_IMAGES = (
    'logo',
    'symbol',
    'favicon',
    'product_placeholder_image',
    'default_social_image',
)


class StoreGeneralForm(DashboardFormMixin, forms.Form):
    """Editable subset of `core.StoreSettings` shown under Settings → General."""

    store_name = forms.CharField(max_length=200)
    store_description = forms.CharField(widget=forms.Textarea, required=False)
    primary_currency = forms.CharField(max_length=3)
    country = forms.CharField(max_length=2)
    core_language = forms.ChoiceField(
        choices=CORE_LANGUAGE_CHOICES,
        required=False,
        label='Core language',
        help_text='Default storefront language — served without a URL prefix. '
        'Other languages you enable get a prefix (e.g. /fr/, /sr/).',
    )
    timezone = forms.CharField(max_length=50, required=False)
    contact_email = forms.EmailField(required=False)
    support_phone = forms.CharField(max_length=30, required=False)
    logo = BrandImageField(
        kind='logo',
        label='Logo',
        help_text='Your full logo, wordmark included. It stands where the shop shows its name: '
        'the header, invoices and emails. PNG or SVG with a transparent background works best.',
    )
    symbol = BrandImageField(
        kind='symbol',
        label='Symbol',
        help_text='A square mark, 512×512 px or larger. Shown where the shop draws a small mark '
        'beside its name, and used as the home-screen and app icon.',
    )
    favicon = BrandImageField(
        kind='favicon',
        label='Browser icon',
        help_text='The small icon in the browser tab. Leave it empty to use the symbol.',
    )
    product_placeholder_image = forms.ImageField(
        required=False,
        help_text='Shown on the storefront when a product has no image of its own.',
    )
    default_social_image = forms.ImageField(
        required=False,
        help_text='Default social/share (Open Graph) image for pages with no image of their '
        'own. 1200×630 recommended. A per-page or SEO URL override still wins.',
    )
    ai_page_help = forms.BooleanField(
        required=False,
        label='AI-assisted tips & help',
        help_text='Show Linda on every dashboard page to explain what you are '
        'looking at and advise what to do. Uses your configured AI provider.',
    )
    ai_daily_briefing = forms.BooleanField(
        required=False,
        label="Linda's daily briefing",
        help_text='Every morning Linda reviews the last 24 hours (sales, '
        'errors, stock, reviews) and posts a briefing with suggested actions '
        'on the dashboard home. Uses your configured AI provider.',
    )
    gdpr_enabled = forms.BooleanField(
        required=False,
        label='GDPR / ePrivacy features',
        help_text='Show the cookie-consent banner and the self-service data '
        'export + account deletion pages. Turn off for stores outside GDPR '
        'jurisdiction (e.g. US-only or B2B).',
    )

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        if instance is not None and 'initial' not in kwargs:
            kwargs['initial'] = {
                f: getattr(instance, f, '')
                for f in (
                    'store_name',
                    'store_description',
                    'primary_currency',
                    'country',
                    'core_language',
                    'timezone',
                    'contact_email',
                    'support_phone',
                    *_GENERAL_IMAGES,
                    'ai_page_help',
                    'ai_daily_briefing',
                    'gdpr_enabled',
                )
            }
        super().__init__(*args, **kwargs)

    def save(self):
        from core.models import StoreSettings

        instance = self.instance or StoreSettings.objects.first() or StoreSettings()
        from django.db.models.fields.files import FieldFile

        for field, cleaned in self.cleaned_data.items():
            value = cleaned
            if field in _GENERAL_IMAGES:
                # A file field left alone comes back as the stored file (or
                # nothing): keep what is there. False is the uploader's X.
                # Until v0.202.0 the X was ignored, so an image could be
                # replaced and never removed. A replaced file stays on disk:
                # emails already sent show the logo by its address, and a
                # freed name would be reused by a later upload while every
                # cache still holds the old picture under it.
                if cleaned is False:
                    value = None
                elif not cleaned or isinstance(cleaned, FieldFile):
                    continue
            setattr(instance, field, value)
        instance.save()
        # Bust the storefront GDPR-switch cache so the toggle takes effect at
        # once, not after the 60s TTL (Redis survives deploys — see landmine).
        from django.core.cache import cache

        with contextlib.suppress(Exception):
            cache.delete('morph:gdpr_enabled')
        return instance


class PermalinksForm(DashboardFormMixin, forms.Form):
    """General → Permalinks: the URL source of truth for dynamic entities.

    Every field is optional.  An empty field falls back to the shipped default
    so a partially filled form can never blank out a URL family.  Validation is
    strict (local path, one ``{slug}``) because these strings feed canonical
    tags, the sitemap and hreflang — see ``core.services.permalinks``.
    """

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        stored = {}
        if instance is not None:
            stored = getattr(instance, 'permalink_templates', None) or {}
            if not isinstance(stored, dict):
                stored = {}
        for key, label, default in _URL_TYPES:
            self.base_fields[key] = forms.CharField(
                max_length=200,
                required=False,
                label=label,
                initial=stored.get(key) or default,
                help_text=_PERMALINK_HELP,
            )
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned = super().clean()
        from core.services.permalinks import PermalinkError, validate_template

        for key, _label, default in _URL_TYPES:
            value = (cleaned.get(key) or '').strip() or default
            try:
                validate_template(key, value)
            except PermalinkError as exc:
                self.add_error(key, str(exc))
        return cleaned

    def save(self):
        from core.models import StoreSettings

        instance = self.instance or StoreSettings.objects.first() or StoreSettings()
        stored = {}
        for key, _label, default in _URL_TYPES:
            value = (self.cleaned_data.get(key) or '').strip()
            # Store only real overrides; the default lives in code so a future
            # default change is picked up by stores that never customised.
            if value and value != default:
                stored[key] = value
        instance.permalink_templates = stored
        instance.save()
        return instance


class StoreNotificationsForm(DashboardFormMixin, forms.Form):
    """SMTP / outbound email — under Settings → Notifications."""

    default_from_email = forms.CharField(
        label='Sender address',
        max_length=200,
        required=False,
        help_text='Customers see the store name beside this address. '
        'Write "Name <address>" to show another name.',
    )
    smtp_host = forms.CharField(label='SMTP host', max_length=200, required=False)
    smtp_port = forms.IntegerField(label='SMTP port', min_value=1, required=False, initial=587)
    smtp_user = forms.CharField(label='SMTP user', max_length=200, required=False)
    smtp_password = forms.CharField(
        label='SMTP password',
        max_length=200,
        required=False,
        widget=forms.PasswordInput(render_value=True),
    )

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        if instance is not None and 'initial' not in kwargs:
            kwargs['initial'] = {
                f: getattr(instance, f, '')
                for f in (
                    'default_from_email',
                    'smtp_host',
                    'smtp_port',
                    'smtp_user',
                    'smtp_password',
                )
            }
        super().__init__(*args, **kwargs)

    def save(self):
        from core.models import StoreSettings

        instance = self.instance or StoreSettings.objects.first() or StoreSettings()
        for field, value in self.cleaned_data.items():
            if field == 'smtp_port' and value is None:
                continue
            setattr(instance, field, value)
        instance.save()
        return instance
