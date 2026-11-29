"""The store's brand images: logo, symbol and browser icon (v0.202.0).

``StoreSettings.logo`` and ``favicon`` existed and could be filled only through
Django's admin, which a live store does not mount; two themes typed their own
monogram, the PWA block put the bookshop's icon on every store and order emails
were headed "Morpheus". ``core/brand.py`` is now the one place every reader asks.

Here: which files may be a brand image (an SVG is checked, not cleaned), what
each reader gets, the icon links a theme's head writes, the ``/favicon.ico``
route, the email header, the sandbox an uploaded SVG is served under, and
setting an image from the store's own media.
"""

# ruff: noqa: PLC0415
from __future__ import annotations

import io
import tempfile
from pathlib import Path
from unittest import mock

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.template import Context, Template, engines
from django.test import RequestFactory, TestCase

from core import brand
from core.models import StoreSettings


def png(size=(512, 512)) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new('RGB', size, (200, 30, 30)).save(out, 'PNG')
    return out.getvalue()


def ico() -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new('RGB', (32, 32), (10, 10, 10)).save(out, 'ICO')
    return out.getvalue()


SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
    b'viewBox="0 0 64 64"><defs><linearGradient id="g"><stop offset="0" stop-color="#111"/>'
    b'</linearGradient><filter id="f"><feGaussianBlur stdDeviation="1"/></filter></defs>'
    b'<style>.a{fill:url(#g)}</style><rect class="a" width="64" height="64" rx="14"/>'
    b'<use xlink:href="#g"/><circle cx="32" cy="32" r="15" fill="url(#g)"/></svg>'
)


def upload(name: str, data: bytes) -> ContentFile:
    return ContentFile(data, name=name)


def store(**images) -> StoreSettings:
    """The store's settings row, with the named brand images saved on it."""
    row = StoreSettings.objects.first() or StoreSettings.objects.create(store_name='Tiny Shop')
    for kind, (name, data) in images.items():
        getattr(row, kind).save(name, ContentFile(data), save=False)
    row.save()
    return row


class SvgCheckTests(TestCase):
    def test_a_plain_drawing_passes(self):
        self.assertEqual(brand.check_svg(SVG), '')

    def test_anything_but_drawing_is_refused(self):
        head = (
            b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">'
        )
        for label, body in (
            ('a script', b'<script>alert(1)</script>'),
            ('an event attribute', b'<rect onload="alert(1)"/>'),
            ('an event attribute in capitals', b'<rect ONCLICK="x()"/>'),
            ('a link', b'<a href="https://example.com"><rect/></a>'),
            ('an embedded page', b'<foreignObject><body/></foreignObject>'),
            ('an embedded picture', b'<image href="https://example.com/t.png"/>'),
            ('an animation', b'<animate attributeName="href" to="javascript:x"/>'),
            ('a use of another file', b'<use xlink:href="https://example.com/x.svg#a"/>'),
            ('a script address', b'<rect fill="JavaScript:alert(1)"/>'),
            ('a paint from another site', b'<rect fill="url(https://example.com/p)"/>'),
            ('an imported style sheet', b'<style>@import url(https://example.com/a.css);</style>'),
            ('a style reaching out', b'<rect style="background:url( //example.com/x )"/>'),
            ('an unknown element', b'<blink/>'),
            # A browser reads a style sheet on past an element inside it.
            (
                'an import after a child',
                b'<style>a{}<title/>@import "http://e.test/x.css";</style>',
            ),
            # CSS escapes spell the same words past a reader of plain text.
            ('an escaped import', b'<style>@\\69mport "http://e.test/x.css";</style>'),
            ('an escaped url', b'<rect style="fill:u\\72l(http://e.test/)"/>'),
            ('an image-set', b'<rect style="fill:image-set(\'http://e.test/a.png\' 1x)"/>'),
            (
                'an address with no scheme',
                b'<rect style="background:image-set(\'//e.test/a\' 1x)"/>',
            ),
        ):
            with self.subTest(label):
                self.assertIn('more than a drawing', brand.check_svg(head + body + b'</svg>'))

    def test_a_doctype_or_an_entity_is_refused_before_it_is_read(self):
        bomb = (
            b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaaaaaaaa">'
            b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]>'
            b'<svg xmlns="http://www.w3.org/2000/svg"><text>&b;</text></svg>'
        )
        self.assertIn('more than a drawing', brand.check_svg(bomb))

    def test_the_doctype_an_older_illustrator_writes_is_let_through(self):
        # It names the public SVG document type and declares nothing.
        exported = (
            b'<?xml version="1.0" encoding="utf-8"?>\n'
            b'<!-- Generator: Adobe Illustrator -->\n'
            b'<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" '
            b'"http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">\n' + SVG
        )
        self.assertEqual(brand.check_svg(exported), '')
        # One that declares anything is not that DOCTYPE.
        with_subset = exported.replace(b'svg11.dtd">', b'svg11.dtd" [<!ENTITY a "b">]>')
        self.assertIn('more than a drawing', brand.check_svg(with_subset))
        self.assertIn(
            'more than a drawing', brand.check_svg(b'<!DOCTYPE svg SYSTEM "x.dtd">' + SVG)
        )

    def test_a_style_sheet_named_from_outside_the_drawing_is_refused(self):
        sheet = (
            b'<?xml version="1.0" encoding="UTF-8"?><?xml-stylesheet href="http://e.test/a.css"?>'
            b'<svg xmlns="http://www.w3.org/2000/svg"><rect/></svg>'
        )
        self.assertIn('more than a drawing', brand.check_svg(sheet))
        # The declaration alone is what every exported SVG starts with.
        plain = b'<?xml version="1.0" encoding="UTF-8"?>\n' + SVG
        self.assertEqual(brand.check_svg(plain), '')
        self.assertEqual(brand.check_svg(b'\xef\xbb\xbf' + plain), '')

    def test_a_file_in_another_encoding_is_not_read_at_all(self):
        # In UTF-16 a DOCTYPE and its entities are not the bytes the check looks for.
        hidden = (
            '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE svg [<!ENTITY a "aaaa">]>'
            '<svg xmlns="http://www.w3.org/2000/svg"><text>&a;</text></svg>'
        )
        for data in (
            hidden.encode('utf-16'),
            hidden.encode('utf-16-le'),
            b'<?xml version="1.0" encoding="ISO-2022-JP"?>' + SVG,
            b'\xff\xfe' + SVG,
        ):
            with self.subTest(data=data[:24]):
                self.assertIn('not an SVG', brand.check_svg(data))

    def test_a_file_that_is_no_svg_says_so(self):
        for data in (b'not xml at all', b'<html><body/></html>', b''):
            with self.subTest(data=data):
                self.assertIn('not an SVG', brand.check_svg(data))


class UploadCheckTests(TestCase):
    def _refused(self, kind, name, data) -> str:
        with self.assertRaises(brand.BrandImageError) as refused:
            brand.check_upload(kind, upload(name, data))
        return str(refused.exception)

    def test_a_picture_and_a_plain_svg_pass(self):
        brand.check_upload('logo', upload('logo.png', png((300, 80))))
        brand.check_upload('symbol', upload('mark.svg', SVG))
        brand.check_upload('favicon', upload('favicon.ico', ico()))

    def test_only_the_tab_icon_may_be_an_ico(self):
        self.assertIn('Upload one of', self._refused('logo', 'logo.ico', ico()))

    def test_other_files_are_refused_by_name_and_by_content(self):
        self.assertIn('Upload one of', self._refused('logo', 'logo.pdf', b'%PDF-1.4'))
        self.assertIn('Upload one of', self._refused('logo', 'logo.html', b'<html/>'))
        self.assertIn('not an image', self._refused('logo', 'logo.png', b'<svg onload=x>'))

    def test_a_file_too_large_is_refused(self):
        big = b'\x89PNG' + b'0' * (brand.MAX_BYTES + 1)
        self.assertIn('under 2 MB', self._refused('symbol', 'mark.png', big))
        padded = SVG.replace(b'</svg>', b'<desc>' + b'x' * brand.SVG_MAX_BYTES + b'</desc></svg>')
        self.assertIn('over 512 KB', self._refused('logo', 'logo.svg', padded))

    def test_an_svg_with_a_script_is_refused_with_the_reason(self):
        said = self._refused('logo', 'logo.svg', SVG.replace(b'<rect', b'<script/><rect'))
        self.assertIn('Export it again as a plain SVG', said)


class BrandTests(TestCase):
    def test_a_store_with_no_image_has_none(self):
        self.assertEqual(brand.brand(), brand.Brand())
        store()
        current = brand.brand()
        self.assertEqual(
            (current.name, current.logo_url, current.symbol_url, current.icon_url),
            ('Tiny Shop', '', '', ''),
        )

    def test_the_symbol_stands_in_for_the_tab_icon_and_is_the_home_screen_icon(self):
        store(symbol=('mark.png', png()))
        current = brand.brand()
        self.assertTrue(current.symbol_url.endswith('.png'))
        self.assertEqual(current.icon_url, current.symbol_url)
        self.assertEqual(current.touch_icon_url, current.symbol_url)
        self.assertEqual(current.icon_type, 'image/png')

    def test_an_icon_of_its_own_wins_the_tab(self):
        store(symbol=('mark.png', png()), favicon=('tab.ico', ico()))
        current = brand.brand()
        self.assertTrue(current.icon_url.endswith('.ico'))
        self.assertEqual(current.icon_type, 'image/x-icon')
        self.assertEqual(current.touch_icon_url, current.symbol_url)

    def test_a_phone_is_not_handed_an_svg_symbol(self):
        store(symbol=('mark.svg', SVG))
        current = brand.brand()
        self.assertTrue(current.icon_url.endswith('.svg'))
        self.assertEqual(current.touch_icon_url, '')

    def test_every_page_gets_the_images(self):
        from core.context_processors import store_settings

        store(logo=('logo.png', png((300, 80))), symbol=('mark.png', png()))
        context = store_settings(RequestFactory().get('/'))
        self.assertTrue(context['STORE_LOGO_URL'].endswith('.png'))
        self.assertEqual(context['STORE_FAVICON_URL'], context['STORE_SYMBOL_URL'])
        self.assertEqual(context['STORE_TOUCH_ICON_URL'], context['STORE_SYMBOL_URL'])


def mark(size=(512, 512), ink=(10, 60, 50), box=(100, 100, 400, 400)) -> bytes:
    """A symbol as designers export one: a mark on a clear ground."""
    from PIL import Image, ImageDraw

    image = Image.new('RGBA', size, (0, 0, 0, 0))
    ImageDraw.Draw(image).rectangle(box, fill=(*ink, 255))
    out = io.BytesIO()
    image.save(out, 'PNG')
    return out.getvalue()


class HomeScreenIconTests(TestCase):
    """iOS paints the clear parts of a home-screen icon black. Montenegro's
    symbol is a dark mark on a clear ground, so v0.202.0 handed iPhones a dark
    mark on black. A symbol with clear parts now goes out as an opaque copy."""

    def _copy(self, url: str):
        from PIL import Image

        self.assertIn(f'/{brand.TOUCH_DIR}/', url)
        with default_storage.open(url.split('/media/', 1)[1], 'rb') as handle:
            image = Image.open(io.BytesIO(handle.read()))
            image.load()
        return image

    def test_a_dark_mark_on_a_clear_ground_is_set_on_white(self):
        store(symbol=('mark.png', mark()))
        current = brand.brand()
        self.assertNotEqual(current.touch_icon_url, current.symbol_url)
        copy = self._copy(current.touch_icon_url)
        self.assertEqual((copy.mode, copy.size), ('RGB', (512, 512)))
        self.assertEqual(copy.getpixel((5, 5)), (255, 255, 255))
        self.assertEqual(copy.getpixel((256, 256)), (10, 60, 50))

    def test_a_light_mark_is_set_on_a_dark_ground(self):
        store(symbol=('mark.png', mark(ink=(250, 250, 240))))
        copy = self._copy(brand.brand().touch_icon_url)
        self.assertEqual(copy.getpixel((5, 5)), (17, 17, 17))
        self.assertEqual(copy.getpixel((256, 256)), (250, 250, 240))

    def test_the_copy_is_a_square_no_larger_than_a_phone_asks_for(self):
        store(symbol=('wide.png', mark(size=(1600, 800), box=(200, 100, 1400, 700))))
        copy = self._copy(brand.brand().touch_icon_url)
        self.assertEqual(copy.size, (brand.TOUCH_EDGE, brand.TOUCH_EDGE))
        # Centred: the band above the mark is ground, the middle is the mark.
        self.assertEqual(copy.getpixel((256, 20)), (255, 255, 255))
        self.assertEqual(copy.getpixel((256, 256)), (10, 60, 50))

    def test_a_long_strip_never_gets_a_ground_the_size_of_its_long_side(self):
        # 8192 x 16 is a small picture, but a square of its long side is 67
        # million pixels (and 32768 x 64, which the pixel cap also passes, is a
        # billion): the picture is shrunk before the ground is made.
        from PIL import Image

        data = mark(size=(8192, 16), box=(1024, 0, 7168, 16))
        store(symbol=('strip.png', data))
        with mock.patch('PIL.Image.new', wraps=Image.new) as new:
            copy = self._copy(brand.brand().touch_icon_url)
        grounds = [call.args[1] for call in new.call_args_list if call.args[:1] == ('RGB',)]
        self.assertEqual(grounds, [(brand.TOUCH_EDGE, brand.TOUCH_EDGE)])
        self.assertEqual(copy.size, (brand.TOUCH_EDGE, brand.TOUCH_EDGE))
        self.assertEqual(copy.getpixel((256, 20)), (255, 255, 255))

    def test_a_palette_image_with_a_clear_colour_is_copied_too(self):
        from PIL import Image

        image = Image.new('P', (64, 64), 0)
        image.putpalette([0, 0, 0, 10, 60, 50] + [0] * 762)
        image.paste(1, (16, 16, 48, 48))
        out = io.BytesIO()
        image.save(out, 'PNG', transparency=0)
        store(symbol=('flat.png', out.getvalue()))
        copy = self._copy(brand.brand().touch_icon_url)
        self.assertEqual(copy.getpixel((2, 2)), (255, 255, 255))
        self.assertEqual(copy.getpixel((32, 32)), (10, 60, 50))

    def test_a_symbol_with_nothing_clear_is_handed_over_as_it_is(self):
        from PIL import Image

        out = io.BytesIO()
        Image.new('RGBA', (512, 512), (200, 30, 30, 255)).save(out, 'PNG')
        for name, data in (('solid.png', png()), ('solid-alpha.png', out.getvalue())):
            with self.subTest(name=name):
                store(symbol=(name, data))
                current = brand.brand()
                self.assertEqual(current.touch_icon_url, current.symbol_url)

    def test_a_symbol_too_large_to_unpack_on_a_page_is_not_copied(self):
        store(symbol=('mark.png', mark(ink=(11, 12, 13))))
        with mock.patch.object(brand, '_TOUCH_MAX_PIXELS', 512 * 512 - 1):
            current = brand.brand()
        self.assertEqual(current.touch_icon_url, current.symbol_url)

    def test_the_copy_is_made_once_and_found_again_by_another_process(self):
        store(symbol=('mark.png', mark(ink=(1, 2, 3))))
        with mock.patch.object(default_storage, 'save', wraps=default_storage.save) as save:
            first = brand.brand().touch_icon_url
            self.assertEqual(brand.brand().touch_icon_url, first)
            brand._TOUCH.clear()  # a process that has not met this symbol yet
            self.assertEqual(brand.brand().touch_icon_url, first)
        self.assertEqual(save.call_count, 1)

    def test_a_symbol_that_cannot_be_copied_is_still_the_icon(self):
        store(symbol=('mark.png', mark(ink=(4, 5, 6))))
        with (
            mock.patch.object(brand, '_opaque_copy', side_effect=OSError('read-only')),
            self.assertLogs('morpheus.brand', level='WARNING'),
        ):
            current = brand.brand()
        self.assertEqual(current.touch_icon_url, current.symbol_url)

    def test_every_page_and_the_icon_links_name_the_copy(self):
        from core.context_processors import store_settings

        store(symbol=('mark.png', mark(ink=(7, 8, 9))))
        context = store_settings(RequestFactory().get('/'))
        touch = context['STORE_TOUCH_ICON_URL']
        self.assertEqual(touch, brand.brand().touch_icon_url)
        self.assertNotEqual(touch, context['STORE_SYMBOL_URL'])
        # The tab icon stays the symbol as uploaded: a browser draws it clear.
        self.assertEqual(context['STORE_FAVICON_URL'], context['STORE_SYMBOL_URL'])
        links = Template('{% load morph %}{% brand_icons %}').render(Context(context))
        self.assertIn(f'<link rel="apple-touch-icon" href="{touch}">', links)
        self.assertIn(f'<link rel="icon" href="{context["STORE_SYMBOL_URL"]}"', links)


class IconLinksTests(TestCase):
    def _links(self, tag='{% brand_icons %}', **context) -> str:
        return Template('{% load morph %}' + tag).render(Context(context))

    def test_with_nothing_uploaded_the_built_in_mark_is_named(self):
        self.assertEqual(
            self._links(STORE_FAVICON_URL='', STORE_TOUCH_ICON_URL=''),
            '<link rel="icon" href="/favicon.ico" type="image/svg+xml">',
        )

    def test_a_theme_may_name_its_own_until_the_store_has_one(self):
        own = self._links(
            '{% brand_icons fallback="montenegro/favicon.ico" %}',
            STORE_FAVICON_URL='',
            STORE_TOUCH_ICON_URL='',
        )
        self.assertIn('montenegro/favicon.ico', own)
        self.assertIn('type="image/x-icon"', own)

        set_ = self._links(
            '{% brand_icons fallback="montenegro/favicon.ico" %}',
            STORE_FAVICON_URL='/media/store/tab.png',
            STORE_TOUCH_ICON_URL='',
        )
        self.assertEqual(set_, '<link rel="icon" href="/media/store/tab.png" type="image/png">')

    def test_the_symbol_is_the_home_screen_icon(self):
        links = self._links(
            STORE_FAVICON_URL='/media/store/mark.png', STORE_TOUCH_ICON_URL='/media/store/mark.png'
        )
        self.assertEqual(links.count('<link'), 2)
        self.assertIn('<link rel="apple-touch-icon" href="/media/store/mark.png">', links)

    def test_a_page_rendered_without_the_stores_context_asks_the_store(self):
        store(favicon=('tab.ico', ico()))
        self.assertIn('.ico" type="image/x-icon"', self._links())

    def test_an_address_is_escaped(self):
        links = self._links(STORE_FAVICON_URL='/media/a"onload="x.png', STORE_TOUCH_ICON_URL='')
        self.assertNotIn('"onload="', links)


class FaviconRouteTests(TestCase):
    def test_the_route_answers_the_icon_the_symbol_or_the_built_in_mark(self):
        built_in = self.client.get('/favicon.ico')
        self.assertEqual(built_in.status_code, 200)
        self.assertEqual(built_in['Content-Type'], 'image/svg+xml')

        store(symbol=('mark.png', png()))
        self.assertTrue(self.client.get('/favicon.ico')['Location'].endswith('.png'))

        store(favicon=('tab.ico', ico()))
        self.assertTrue(self.client.get('/favicon.ico')['Location'].endswith('.ico'))


class EmailHeaderTests(TestCase):
    def _email(self) -> str:
        return Template(
            '{% extends "emails/_layout.html" %}{% block body %}Hello{% endblock %}'
        ).render(Context({}))

    def test_an_email_is_headed_with_the_stores_name(self):
        store()
        html = self._email()
        self.assertIn('<h1>Tiny Shop</h1>', html)
        self.assertNotIn('Morpheus', html)

    def test_with_a_logo_the_email_shows_it_by_its_full_address(self):
        store(logo=('logo.png', png((300, 80))))
        html = self._email()
        self.assertRegex(
            html, r'<img src="https?://[^"]+/media/store/logo[^"]*\.png" alt="Tiny Shop"'
        )
        self.assertNotIn('<h1>', html)

    def test_an_svg_logo_stays_out_of_an_email(self):
        # The large mail clients do not draw one; the name is shown instead.
        store(logo=('logo.svg', SVG))
        html = self._email()
        self.assertIn('<h1>Tiny Shop</h1>', html)
        self.assertNotIn('<img', html)

    def test_an_email_that_names_the_store_itself_still_does(self):
        store()
        html = Template(
            '{% extends "emails/_layout.html" %}{% block storename %}{{ store_name }}{% endblock %}'
        ).render(Context({'store_name': 'From The Sender'}))
        self.assertIn('<h1>From The Sender</h1>', html)


class SvgSandboxTests(TestCase):
    def test_an_uploaded_svg_is_served_where_nothing_in_it_can_run(self):
        from core.media import SVG_POLICY, serve_media

        with tempfile.TemporaryDirectory() as root:
            Path(root, 'store').mkdir()
            Path(root, 'store', 'logo.svg').write_bytes(SVG)
            Path(root, 'store', 'logo.png').write_bytes(png((10, 10)))
            request = RequestFactory().get('/media/store/logo.svg')
            drawn = serve_media(request, 'store/logo.svg', document_root=root)
            photo = serve_media(request, 'store/logo.png', document_root=root)

        self.assertEqual(drawn['Content-Security-Policy'], SVG_POLICY)
        self.assertIn('sandbox', SVG_POLICY)
        self.assertEqual(drawn['X-Content-Type-Options'], 'nosniff')
        self.assertNotIn('Content-Security-Policy', photo)


class FromMediaTests(TestCase):
    def setUp(self):
        self.path = default_storage.save('library/aa/logo.png', ContentFile(png((300, 80))))
        self.addCleanup(default_storage.delete, self.path)

    def test_an_image_in_the_stores_media_becomes_the_logo_as_a_copy(self):
        for source in (
            f'/media/{self.path}',
            f'https://another.example/media/{self.path}',
            self.path,
        ):
            with self.subTest(source=source):
                url = brand.set_from_media('logo', source)
                self.assertIn('/store/', url)
                self.assertEqual(brand.brand().logo_url, url)
        # The original is still the library's own file.
        self.assertTrue(default_storage.exists(self.path))

    def test_what_is_not_an_image_of_this_store_is_refused(self):
        default_storage.save('digital/book.png', ContentFile(png((10, 10))))
        self.addCleanup(default_storage.delete, 'digital/book.png')
        default_storage.save('library/aa/notes.txt', ContentFile(b'hello'))
        self.addCleanup(default_storage.delete, 'library/aa/notes.txt')
        for source, said in (
            ('/media/library/aa/missing.png', 'no such file'),
            ('/media/../morph/settings.py', "store's media"),
            ('/media/digital/book.png', "store's media"),
            ('/media/library/aa/notes.txt', 'Upload one of'),
            ('', "store's media"),
        ):
            with self.subTest(source=source), self.assertRaises(brand.BrandImageError) as refused:
                brand.set_from_media('logo', source)
            self.assertIn(said, str(refused.exception))
        self.assertEqual(brand.brand().logo_url, '')

    def test_an_image_is_taken_off_and_its_file_stays(self):
        url = brand.set_from_media('symbol', self.path)
        stored = StoreSettings.objects.first().symbol.name
        self.assertTrue(brand.clear('symbol'))
        self.assertEqual(brand.brand().symbol_url, '')
        # Emails already sent show it by its address.
        self.assertTrue(default_storage.exists(stored), url)
        self.assertFalse(brand.clear('symbol'))


class _Theme:
    """A theme that ships brand images, with its config kept in memory."""

    name = 'montenegro'
    brand_images = {
        'logo': 'brand/montenegro-experience-logo-transparent-v2.png',
        'symbol': 'brand/montenegro-experience-icon-v2.png',
        'favicon': 'brand/montenegro-experience-favicon-v2.ico',
    }
    brand_replaces: dict = {}

    def __init__(self, **overrides):
        self.config: dict = {}
        for key, value in overrides.items():
            setattr(self, key, value)

    def get_config(self) -> dict:
        return self.config

    def set_config(self, key, value) -> None:
        self.config = {**self.config, key: value}


class AdoptThemeImagesTests(TestCase):
    """A theme drawn for one store ships that store's logo, and the store's
    settings take it once.

    Montenegro's approved logo was written into its theme's templates and set on
    the live store by hand (2026-11-26); the next deploy put the typed monogram
    back. It is the store's own data now, and no deploy takes it away or puts
    back one the merchant removed.
    """

    def _adopt(self, theme) -> list[str]:
        from themes.registry import theme_registry

        with mock.patch.object(type(theme_registry), 'active', new=theme):
            return brand.adopt_theme_images()

    def test_a_store_with_no_images_takes_the_themes(self):
        store()
        theme = _Theme()

        self.assertEqual(self._adopt(theme), ['logo', 'symbol', 'favicon'])

        row = StoreSettings.objects.first()
        self.assertTrue(row.logo.name.startswith('store/montenegro-experience-logo'))
        self.assertEqual(brand.pixel_size(row.logo), (1146, 317))
        self.assertEqual(brand.pixel_size(row.symbol), (512, 512))
        self.assertTrue(row.favicon.name.endswith('.ico'))
        self.assertEqual(set(theme.config[brand.ADOPTED_KEY]), {'logo', 'symbol', 'favicon'})

    def test_the_shipped_symbol_reaches_a_phone_on_white(self):
        # Montenegro's emblem is a dark mark on a clear ground (86 % of it is
        # clear), which an iPhone's home screen showed on black.
        from PIL import Image

        store()
        self._adopt(_Theme())

        current = brand.brand()
        self.assertIn(f'/{brand.TOUCH_DIR}/', current.touch_icon_url)
        with default_storage.open(current.touch_icon_url.split('/media/', 1)[1], 'rb') as handle:
            copy = Image.open(io.BytesIO(handle.read()))
            copy.load()
        self.assertEqual((copy.mode, copy.size), ('RGB', (512, 512)))
        self.assertEqual(copy.getpixel((4, 4)), (255, 255, 255))
        # The browser's tab keeps the clear emblem.
        self.assertTrue(current.symbol_url.endswith('.png'))
        self.assertNotIn(brand.TOUCH_DIR, current.symbol_url)

    def test_what_the_store_already_has_is_kept(self):
        row = store(logo=('our-own.png', png((300, 80))))
        own = row.logo.name

        self.assertEqual(self._adopt(_Theme()), ['symbol', 'favicon'])
        self.assertEqual(StoreSettings.objects.first().logo.name, own)

    def test_an_earlier_draft_the_theme_names_is_replaced(self):
        import hashlib

        draft = png((400, 110))
        store(logo=('montenegro-experience-logo.png', draft))
        theme = _Theme(brand_replaces={'logo': (hashlib.sha256(draft).hexdigest(),)})

        self.assertIn('logo', self._adopt(theme))
        self.assertEqual(brand.pixel_size(StoreSettings.objects.first().logo), (1146, 317))

    def test_it_is_taken_once_so_a_removed_or_replaced_image_stays_that_way(self):
        store()
        theme = _Theme()
        self._adopt(theme)

        brand.clear('logo')
        store(symbol=('new-mark.png', png()))
        replaced = StoreSettings.objects.first().symbol.name

        self.assertEqual(self._adopt(theme), [])
        row = StoreSettings.objects.first()
        self.assertFalse(row.logo)
        self.assertEqual(row.symbol.name, replaced)

    def test_a_store_that_kept_its_own_is_not_handed_the_themes_later(self):
        store(logo=('our-own.png', png((300, 80))))
        theme = _Theme()
        self._adopt(theme)

        brand.clear('logo')

        self.assertEqual(self._adopt(theme), [])
        self.assertFalse(StoreSettings.objects.first().logo)

    def test_a_store_that_is_not_set_up_is_left_alone(self):
        # Making its settings row here would give it the default name.
        self.assertEqual(self._adopt(_Theme()), [])
        self.assertFalse(StoreSettings.objects.exists())

    def test_a_file_outside_the_themes_folder_is_not_read(self):
        store()
        theme = _Theme(
            brand_images={'logo': '../dot_books/theme.py', 'symbol': 'brand/missing.png'}
        )
        with self.assertLogs('morpheus.brand', level='ERROR'):
            self.assertEqual(self._adopt(theme), [])
        self.assertFalse(StoreSettings.objects.first().logo)

    def test_a_theme_that_ships_none_changes_nothing(self):
        store()
        self.assertEqual(self._adopt(_Theme(brand_images={})), [])

    def _saved_as_active(self, name):
        from themes.models import ThemeConfig
        from themes.registry import theme_registry

        ThemeConfig.objects.create(theme_name=name, is_active=True)
        # The real theme keeps its config in memory; the row rolls back with the test.
        self.addCleanup(theme_registry.get(name).invalidate_config_cache)

    def test_the_theme_saved_as_active_is_asked_not_the_environments(self):
        # A deploy's migrate serves no request, so the registry still holds the
        # environment's theme. This store chose Montenegro in the dashboard.
        from themes.models import ThemeConfig

        store()
        self._saved_as_active('montenegro')

        taken = self._adopt(_Theme(name='dot_books', brand_images={}))

        self.assertEqual(taken, ['logo', 'symbol', 'favicon'])
        row = ThemeConfig.objects.get(theme_name='montenegro')
        self.assertTrue(row.is_active)
        self.assertEqual(set(row.config[brand.ADOPTED_KEY]), {'logo', 'symbol', 'favicon'})

    def test_a_store_on_another_theme_is_not_handed_the_environments_artwork(self):
        store()
        self._saved_as_active('dot_books')

        self.assertEqual(self._adopt(_Theme()), [])
        self.assertFalse(StoreSettings.objects.first().logo)

    def test_a_saved_theme_that_is_gone_falls_back_to_the_environments(self):
        from themes.models import ThemeConfig

        store()
        ThemeConfig.objects.create(theme_name='no_longer_shipped', is_active=True)

        self.assertEqual(self._adopt(_Theme()), ['logo', 'symbol', 'favicon'])

    def test_a_test_run_never_adopts_on_its_own(self):
        from themes.registry import theme_registry

        store()
        with mock.patch.object(type(theme_registry), 'active', new=_Theme()):
            brand.after_migrate(sender=None)
        self.assertFalse(StoreSettings.objects.first().logo)


class ShippedBrandFilesTests(TestCase):
    """Every image a theme ships can be a brand image, and is where it says."""

    def test_each_declared_file_exists_and_passes_the_upload_check(self):
        from django.conf import settings

        from themes.registry import theme_registry

        shipping = [t for t in theme_registry.all_themes() if getattr(t, 'brand_images', None)]
        self.assertIn('montenegro', [t.name for t in shipping])
        for theme in shipping:
            for kind, relative in theme.brand_images.items():
                with self.subTest(theme=theme.name, kind=kind):
                    self.assertIn(kind, brand.KINDS)
                    source = Path(settings.MORPHEUS_THEMES_DIR) / theme.name / relative
                    self.assertTrue(source.is_file(), source)
                    brand.check_upload(kind, upload(source.name, source.read_bytes()))


class FallbackStorefrontTests(TestCase):
    """The storefront without a theme typed "M" and "Morpheus" for every store."""

    def test_its_template_reads_the_stores_brand(self):
        root = Path(__file__).resolve().parents[2]
        text = (root / 'plugins/installed/storefront/templates/storefront/base.html').read_text()
        engines['django'].from_string(text)  # it compiles
        self.assertIn('{% brand_icons %}', text)
        for name in ('STORE_LOGO_URL', 'STORE_SYMBOL_URL', 'STORE_NAME'):
            self.assertIn(name, text)
        self.assertNotIn('rel="icon"', text)
