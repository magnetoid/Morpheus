"""The store's brand images: its logo, its symbol and its browser icon (v0.202.0).

A store's marks were theme files. Two travel themes typed a monogram and a
wordmark into their templates, the PWA block put the bookshop's icon on every
store, order emails were headed "Morpheus", and the two columns that did exist
(``StoreSettings.logo``, ``favicon``) could be filled only through Django's
admin, which a live store does not mount. The merchant now uploads three images
under Settings → General, and every surface asks this module for them:

- **logo**: the full logo, wordmark included. Where a theme shows the store's
  name as its mark, the logo stands there instead. Also on invoices, in emails
  and as the Organization's logo in the page's structured data.
- **symbol**: a square mark. Where a theme draws a monogram beside the name,
  the symbol stands there; it is also the phone's home-screen icon and the
  installed app's icon, and the browser tab's icon until a separate one is set.
- **favicon**: the browser tab's icon, when it should differ from the symbol.

Each is optional, and a store that sets none looks as it did before: every
reader falls back to what the theme ships.

An SVG is accepted because that is what a logo is drawn in, and it is checked,
not cleaned: a file with anything but plain drawing in it (a script, an event
attribute, a link or an embedded file) is refused with the reason, and the
merchant exports it again. Pages only ever show it through ``<img>``, where a
script cannot run, and ``core.media`` serves every SVG under a sandbox.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from dataclasses import dataclass
from xml.etree import ElementTree

logger = logging.getLogger('morpheus.brand')

#: Where a theme's config keeps which of its shipped images the store has taken.
ADOPTED_KEY = 'brand_adopted'

#: What each image is, as the settings page and Linda's tools say it.
KINDS = {
    'logo': 'Logo',
    'symbol': 'Symbol',
    'favicon': 'Browser icon',
}
_RASTER = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.avif')
#: The file types each image may be. A tab icon may also be a classic .ico.
ALLOWED = {
    'logo': (*_RASTER, '.svg'),
    'symbol': (*_RASTER, '.svg'),
    'favicon': (*_RASTER, '.svg', '.ico'),
}
MAX_BYTES = 2 * 1024 * 1024
#: A logo drawn as SVG is a few kilobytes; a large one carries an embedded photo.
SVG_MAX_BYTES = 512 * 1024

_MIME = {
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
    '.gif': 'image/gif',
    '.avif': 'image/avif',
    '.ico': 'image/x-icon',
}

#: The drawing elements a logo is made of. Nothing that runs, links or embeds:
#: no script, no foreignObject, no <a>, no <image>, no animation.
_SVG_ELEMENTS = frozenset(
    {
        'svg',
        'g',
        'defs',
        'symbol',
        'use',
        'title',
        'desc',
        'metadata',
        'style',
        'path',
        'rect',
        'circle',
        'ellipse',
        'line',
        'polyline',
        'polygon',
        'text',
        'tspan',
        'textPath',
        'linearGradient',
        'radialGradient',
        'stop',
        'clipPath',
        'mask',
        'pattern',
        'filter',
    }
)
_SVG_REFUSED = (
    'This SVG holds more than a drawing (a script, a link, an embedded file or an '
    'animation). Export it again as a plain SVG, or upload a PNG.'
)


class BrandImageError(ValueError):
    """An image that cannot be a brand image. The message is fit for the merchant."""


def _local(name: str) -> str:
    """An element or attribute name without its namespace."""
    return name.rsplit('}', 1)[-1]


#: What a style or an attribute of a drawing never needs, and what reaches
#: outside the file when it is there. A backslash is a CSS escape, which spells
#: any of the others past a reader that looks for the plain word.
_REACHES_OUT = ('\\', 'javascript:', 'expression(', '@import', 'image-set(', 'image(', 'src(', '//')


def _unsafe_text(value: str) -> bool:
    """Whether a style or attribute value reaches outside the file."""
    text = ''.join((value or '').split()).lower()
    if any(mark in text for mark in _REACHES_OUT):
        return True
    # A paint may point at a gradient in the same file, and nowhere else.
    rest = text.replace('url(#', '').replace("url('#", '').replace('url("#', '')
    return 'url(' in rest


def _more_than_drawing(element) -> bool:
    """Whether one SVG element is, or carries, something a drawing has no use for."""
    name = _local(element.tag) if isinstance(element.tag, str) else ''
    # The filter primitives (feGaussianBlur, feOffset…) are drawing too.
    known = name in _SVG_ELEMENTS or (name.startswith('fe') and name[2:3].isupper())
    # All of a style sheet's text: a browser reads on past an element inside it.
    if not known or (name == 'style' and _unsafe_text(''.join(element.itertext()))):
        return True
    for attribute, value in element.attrib.items():
        key = _local(attribute).lower()
        # An event handler, a link out of the file, or a value that reaches out.
        outside = key == 'href' and not (value or '').strip().startswith('#')
        if key.startswith('on') or outside or _unsafe_text(value):
            return True
    return False


#: `<!DOCTYPE svg PUBLIC "…" "…">` and nothing more: no internal subset.
_PLAIN_DOCTYPE = re.compile(
    r'<!DOCTYPE\s+svg(?:\s+PUBLIC\s+"[^"<>\[\]]*"(?:\s+"[^"<>\[\]]*")?)?\s*>', re.IGNORECASE
)


def _readable(data: bytes) -> str | None:
    """The file as UTF-8 text; None when it is written any other way. The checks
    below read characters, and a UTF-16 file hid a DOCTYPE from them."""
    if b'\x00' in data:
        return None
    try:
        text = data.removeprefix(b'\xef\xbb\xbf').decode('utf-8')
    except UnicodeDecodeError:
        return None
    opening = text.lstrip()[:200].lower()
    declared = opening[: opening.find('?>')] if opening.startswith('<?xml') else ''
    if 'encoding' in declared and 'utf-8' not in declared:
        return None
    return text


def check_svg(data: bytes) -> str:
    """Why this SVG cannot be a brand image, or '' when it can."""
    text = _readable(data)
    if text is None:
        return 'That file is not an SVG we can read.'
    # The public SVG DOCTYPE an older Illustrator writes names no entity; it is
    # taken out and never reaches the parser. Any other DOCTYPE can declare
    # entities that expand without end.
    text = _PLAIN_DOCTYPE.sub('', text, count=1)
    lowered = text.lower()
    # A processing instruction can name a style sheet on another site. The one
    # `<?` a plain SVG has is its XML declaration.
    instructions = lowered.count('<?') - (1 if lowered.lstrip().startswith('<?xml ') else 0)
    if '<!doctype' in lowered or '<!entity' in lowered or instructions:
        return _SVG_REFUSED
    try:
        # The stdlib parser is unsafe on a file that declares entities; every
        # DOCTYPE but the plain public one, and every entity, was refused above.
        root = ElementTree.fromstring(text.encode('utf-8'))  # noqa: S314  # nosec B314
    except ElementTree.ParseError:
        root = None
    if root is None or _local(root.tag) != 'svg':
        return 'That file is not an SVG we can read.'
    return _SVG_REFUSED if any(_more_than_drawing(e) for e in root.iter()) else ''


def extension(name: str) -> str:
    return os.path.splitext((name or '').split('?', 1)[0])[1].lower()


def mime(name: str) -> str:
    """The media type a file or URL is, by its extension; '' when unknown."""
    return _MIME.get(extension(name), '')


def is_raster(name: str) -> bool:
    return extension(name) in _RASTER


def check_upload(kind: str, upload) -> None:
    """Raise ``BrandImageError`` unless ``upload`` (a file with ``name``,
    ``size``, ``read`` and ``seek``) can be the store's ``kind`` image."""
    allowed = ALLOWED[kind]
    ext = extension(getattr(upload, 'name', ''))
    if ext not in allowed:
        kinds = ', '.join(a.lstrip('.').upper() for a in allowed if a != '.jpeg')
        raise BrandImageError(f'Upload one of: {kinds}.')
    size = int(getattr(upload, 'size', 0) or 0)
    if ext == '.svg':
        if size > SVG_MAX_BYTES:
            raise BrandImageError(
                'This SVG is over 512 KB, which usually means a photo is embedded in it. '
                'Export the drawing alone, or upload a PNG.'
            )
        upload.seek(0)
        reason = check_svg(upload.read())
        upload.seek(0)
        if reason:
            raise BrandImageError(reason)
        return
    if size > MAX_BYTES:
        raise BrandImageError('Keep the image under 2 MB.')
    try:
        from PIL import Image  # noqa: PLC0415

        upload.seek(0)
        with Image.open(upload) as image:
            image.verify()
    except Exception:  # noqa: BLE001 — whatever Pillow says, it is not an image
        raise BrandImageError('That file is not an image we can read.') from None
    finally:
        upload.seek(0)


@dataclass(frozen=True)
class Brand:
    """The store's brand images as their readers need them. Every URL is ''
    when the store has not set that image."""

    name: str = ''
    logo_url: str = ''
    symbol_url: str = ''
    #: The browser tab's icon: the one uploaded for it, else the symbol.
    icon_url: str = ''
    #: The home-screen icon: the symbol as a phone can draw it (``touch_icon``).
    touch_icon_url: str = ''

    @property
    def icon_type(self) -> str:
        return mime(self.icon_url)

    @property
    def email_logo_url(self) -> str:
        """The logo for an email: absolute, and never an SVG, which the large
        mail clients do not draw."""
        if not self.logo_url or not is_raster(self.logo_url):
            return ''
        from core.utils.site import absolutize  # noqa: PLC0415

        return absolutize(self.logo_url)


#: A brand file's pixel size by its name. A name is never reused (a replaced
#: file stays), so what was read once stays true for the life of the process.
_SIZES: dict[str, tuple[int, int] | None] = {}


def pixel_size(stored) -> tuple[int, int] | None:
    """``(width, height)`` of a stored brand image, so its ``<img>`` can say so
    and the page does not move when it loads. None for an SVG, an empty field
    or a file that cannot be read."""
    name = getattr(stored, 'name', '') or ''
    if not name or not is_raster(name):
        return None
    if name not in _SIZES:
        try:
            from django.core.files.images import get_image_dimensions  # noqa: PLC0415

            width, height = get_image_dimensions(stored)
            _SIZES[name] = (int(width), int(height)) if width and height else None
        except Exception:  # noqa: BLE001 — a missing file has no size
            _SIZES[name] = None
    return _SIZES[name]


def _url(row, field: str) -> str:
    stored = getattr(row, field, None)
    try:
        return stored.url if stored else ''
    except Exception:  # noqa: BLE001 — a missing file must not fail a page
        return ''


#: Where a symbol's opaque copy for a phone's home screen is kept.
TOUCH_DIR = 'store/home-screen'
#: The copy's longest edge in pixels, and so the largest ground ever made: the
#: largest a phone asks for.
TOUCH_EDGE = 512
#: Visible art brighter than this on average is set on a dark ground.
_LIGHT_ART = 170
#: A symbol with more pixels than this is not copied: a small file can unpack
#: into hundreds of megabytes, and a page must never pay that.
_TOUCH_MAX_PIXELS = 4096 * 4096
#: A symbol's home-screen icon by the symbol's stored name ('' = the symbol
#: itself). A name is never reused, so the answer holds for the process.
_TOUCH: dict[str, str] = {}


def touch_icon(stored) -> str:
    """The home-screen icon for a stored symbol: '' for an SVG or an empty
    field (a phone cannot draw an SVG), the symbol itself when nothing in it is
    clear, else an opaque copy of it.

    iOS paints the clear parts of a home-screen icon black, so a dark mark on a
    clear ground reaches the phone as a black square. The copy sets the mark,
    centred on a square, on white, or on near-black when the mark is itself
    light. It is made once, the first time a page asks, and kept beside the
    brand files under a name taken from the symbol's bytes. Never raises: a
    symbol that cannot be read or copied is handed over as it is.
    """
    name = getattr(stored, 'name', '') or ''
    if not name or not is_raster(name):
        return ''
    if name not in _TOUCH:
        try:
            _TOUCH[name] = _opaque_copy(stored)
        except Exception:  # noqa: BLE001 — the symbol as uploaded beats no icon
            logger.warning('brand: no home-screen copy of %s', name, exc_info=True)
            _TOUCH[name] = ''
    if _TOUCH[name]:
        return _TOUCH[name]
    try:
        return stored.url
    except Exception:  # noqa: BLE001 — a missing file must not fail a page
        return ''


def _opaque_copy(stored) -> str:
    """The address of ``stored`` set on an opaque ground, or '' when the image
    has nothing clear in it and needs no copy."""
    import hashlib  # noqa: PLC0415
    import io  # noqa: PLC0415

    from django.core.files.base import ContentFile  # noqa: PLC0415
    from django.core.files.storage import default_storage  # noqa: PLC0415
    from PIL import Image, ImageStat  # noqa: PLC0415

    with stored.open('rb') as handle:
        data = handle.read()
    with Image.open(io.BytesIO(data)) as image:
        if image.mode not in ('RGBA', 'LA', 'PA') and 'transparency' not in image.info:
            return ''
        if image.width * image.height > _TOUCH_MAX_PIXELS:
            return ''
        art = image.convert('RGBA')
    alpha = art.getchannel('A')
    if alpha.getextrema()[0] == 255:  # noqa: PLR2004 — fully opaque
        return ''
    copy = f'{TOUCH_DIR}/{hashlib.sha256(data).hexdigest()[:16]}.png'
    if not default_storage.exists(copy):
        # Shrink first, square second. The pixel cap above bounds the picture,
        # not the square of its long side: a 32768 x 64 strip passes it, and a
        # ground that size would be gigabytes on a page's worker.
        art.thumbnail((TOUCH_EDGE, TOUCH_EDGE), Image.LANCZOS)
        seen = ImageStat.Stat(art.convert('L'), mask=art.getchannel('A'))
        light = bool(seen.count[0]) and seen.mean[0] > _LIGHT_ART
        side = max(art.size)
        ground = Image.new('RGB', (side, side), (17, 17, 17) if light else (255, 255, 255))
        ground.paste(art, ((side - art.width) // 2, (side - art.height) // 2), art)
        out = io.BytesIO()
        ground.save(out, 'PNG', optimize=True)
        copy = default_storage.save(copy, ContentFile(out.getvalue()))
    return default_storage.url(copy)


def brand() -> Brand:
    """The store's brand images. Never raises: a store without a settings row,
    or a database that cannot answer, has none."""
    try:
        from core.models import StoreSettings  # noqa: PLC0415

        row = StoreSettings.objects.first()
    except Exception:  # noqa: BLE001 — the database may be absent
        row = None
    if row is None:
        return Brand()
    symbol = _url(row, 'symbol')
    return Brand(
        name=(row.store_name or '').strip(),
        logo_url=_url(row, 'logo'),
        symbol_url=symbol,
        icon_url=_url(row, 'favicon') or symbol,
        touch_icon_url=touch_icon(getattr(row, 'symbol', None)),
    )


def _media_path(source: str) -> str:
    """The path inside the store's media that ``source`` names: a ``/media/…``
    address, a full address of it, or the path itself. Only ever read from this
    store's own storage: the host of a full address is ignored, never fetched."""
    import posixpath  # noqa: PLC0415
    from urllib.parse import unquote, urlsplit  # noqa: PLC0415

    from django.conf import settings  # noqa: PLC0415

    from core.media import is_private  # noqa: PLC0415

    path = unquote(urlsplit((source or '').strip()).path)
    media_url = urlsplit(settings.MEDIA_URL or '/media/').path or '/media/'
    if path.startswith(media_url):
        path = path[len(media_url) :]
    path = posixpath.normpath(path.lstrip('/'))
    if not path or path.startswith(('..', '/')) or path == '.' or is_private(path):
        raise BrandImageError("Name an image in this store's media, such as /media/…/logo.png.")
    return path


def set_from_media(kind: str, source: str) -> str:
    """Make an image already in the store's media its ``kind`` image and return
    the new address. The file is copied, never shared: the media library deletes
    its file with its row. Raises ``BrandImageError`` with words for the merchant."""
    from django.core.files.base import ContentFile  # noqa: PLC0415
    from django.core.files.storage import default_storage  # noqa: PLC0415

    from core.models import StoreSettings  # noqa: PLC0415

    if kind not in KINDS:
        raise BrandImageError(f'Choose one of: {", ".join(KINDS)}.')
    path = _media_path(source)
    if not default_storage.exists(path):
        raise BrandImageError("There is no such file in this store's media.")
    with default_storage.open(path, 'rb') as handle:
        data = handle.read(MAX_BYTES + 1)
    upload = ContentFile(data, name=os.path.basename(path))
    check_upload(kind, upload)
    row = StoreSettings.objects.first() or StoreSettings()
    getattr(row, kind).save(upload.name, upload, save=False)
    row.save()
    return _url(row, kind)


def clear(kind: str) -> bool:
    """Take the store's ``kind`` image off; True when there was one. The file
    stays where it is: emails already sent show it by its address."""
    from core.models import StoreSettings  # noqa: PLC0415

    if kind not in KINDS:
        raise BrandImageError(f'Choose one of: {", ".join(KINDS)}.')
    row = StoreSettings.objects.first()
    if row is None or not getattr(row, kind):
        return False
    setattr(row, kind, None)
    row.save()
    return True


def _digest(stored) -> str:
    """sha256 of a stored brand file; '' when it cannot be read."""
    try:
        with stored.open('rb') as handle:
            return hashlib.sha256(handle.read(MAX_BYTES + 1)).hexdigest()
    except Exception:  # noqa: BLE001 — a file that is gone has no digest
        return ''


def _store_theme():
    """The theme this store runs: the one saved as active (the theme page,
    Linda's ``theme.activate``), else the environment's.

    A deploy's migrate serves no request, and the registry learns the saved
    theme only from the request middleware: until then it holds the
    environment's. Asked there, a store that chose its theme in the dashboard
    would be handed another theme's artwork, or none of its own.
    """
    from django.db import DatabaseError  # noqa: PLC0415

    from themes.registry import theme_registry  # noqa: PLC0415

    saved = None
    try:
        from themes.models import ThemeConfig  # noqa: PLC0415

        saved = (
            ThemeConfig.objects.filter(is_active=True).values_list('theme_name', flat=True).first()
        )
    except (DatabaseError, ImportError, LookupError):
        saved = None
    return (theme_registry.get(saved) if saved else None) or theme_registry.active


def adopt_theme_images() -> list[str]:
    """Take the brand images the store's theme ships into the store's settings,
    and return the kinds taken.

    A theme drawn for one store ships that store's approved logo, symbol and
    browser icon (``MorpheusTheme.brand_images``). The store's settings take
    each one once, while that image is still empty there, or still holds a file
    the theme names as replaced. After that it is the merchant's: what was taken
    is written down by its digest (in the theme's config), so an image the
    merchant removes or replaces is never put back by the next deploy.

    Run after a deploy's migrations (``core.apps``). It changes nothing on a
    store with no settings row: creating one would give the store a name.
    """
    from pathlib import Path  # noqa: PLC0415

    from django.conf import settings  # noqa: PLC0415
    from django.core.files.base import ContentFile  # noqa: PLC0415

    from core.models import StoreSettings  # noqa: PLC0415

    theme = _store_theme()
    shipped = dict(getattr(theme, 'brand_images', None) or {})
    row = StoreSettings.objects.first() if shipped else None
    if row is None:
        return []
    replaces = getattr(theme, 'brand_replaces', None) or {}
    root = (Path(settings.MORPHEUS_THEMES_DIR) / theme.name).resolve()
    taken = dict(theme.get_config().get(ADOPTED_KEY) or {})
    seen = dict(taken)
    adopted: list[str] = []
    for kind, relative in shipped.items():
        source = (root / relative).resolve()
        if kind not in KINDS or root not in source.parents or not source.is_file():
            logger.error('brand: theme %s ships no usable %s at %s', theme.name, kind, relative)
            continue
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if seen.get(kind) == digest:
            continue
        seen[kind] = digest
        current = getattr(row, kind)
        if current and _digest(current) not in replaces.get(kind, ()):
            continue  # the store has its own
        upload = ContentFile(data, name=source.name)
        try:
            check_upload(kind, upload)
        except BrandImageError as refused:
            logger.error('brand: theme %s ships a %s we refuse: %s', theme.name, kind, refused)
            continue
        getattr(row, kind).save(source.name, upload, save=False)
        adopted.append(kind)
    if adopted:
        row.save()
        logger.info('brand: took %s from the %s theme', ', '.join(adopted), theme.name)
    if seen != taken:
        theme.set_config(ADOPTED_KEY, seen)
    return adopted


def after_migrate(sender, using=None, **kwargs) -> None:
    """``post_migrate`` receiver for core: once per deploy's migrate. Never
    under tests, where the active theme and the settings row belong to the test."""
    from django.conf import settings  # noqa: PLC0415
    from django.db import DEFAULT_DB_ALIAS  # noqa: PLC0415

    if (using or DEFAULT_DB_ALIAS) != DEFAULT_DB_ALIAS or getattr(
        settings, '_RUNNING_TESTS', False
    ):
        return
    try:
        adopt_theme_images()
    except Exception:  # noqa: BLE001 — a logo is no reason to fail a deploy
        logger.exception("brand: could not take the theme's images")
