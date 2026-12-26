"""What a host may upload as a photo.

The host pages take files from anyone with a vendor account and store them
under the public media folder, so a file is kept only when Pillow reads it as
one of the photo formats and its name says the same.
"""

from __future__ import annotations

import os

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 40_000_000
_FORMATS = {
    '.jpg': 'JPEG',
    '.jpeg': 'JPEG',
    '.png': 'PNG',
    '.webp': 'WEBP',
    '.gif': 'GIF',
}


def photo_problem(upload) -> str:
    """Why ``upload`` is not stored as a photo; '' when it may be."""
    from PIL import Image

    name = os.path.basename(upload.name or '')
    expected = _FORMATS.get(os.path.splitext(name)[1].lower())
    if expected is None:
        return f'{name}: photos must be JPG, PNG, WebP or GIF files.'
    if (upload.size or 0) > MAX_BYTES:
        return f'{name} is over {MAX_BYTES // (1024 * 1024)} MB.'
    try:
        upload.seek(0)
        with Image.open(upload) as image:
            width, height = image.size
            if width * height > MAX_PIXELS:
                return f'{name} is too large; use a photo under 40 megapixels.'
            if image.format != expected:
                return f'{name} is not the kind of file its name says.'
            image.verify()
    except Exception:  # noqa: BLE001 — whatever Pillow says, it is not a photo
        return f'{name} could not be read as a photo.'
    finally:
        upload.seek(0)
    return ''
