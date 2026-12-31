"""The Hyper theme: a hyperbaric-chamber shop sold by quote (v0.229.0).

Its copy never makes a health claim and carries no bookshop or survival words,
it calls no font host and shows no image from another site, its pages render,
a chamber sold by quote shows "Price on request" and the request form, and the
facts band and the WhatsApp line show only what the merchant typed.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

from django.test import TestCase, override_settings
from djmoney.money import Money

from plugins.installed.catalog.models import Category, Product
from plugins.installed.metafields.models import Metafield
from plugins.installed.quote_requests.selling import mark
from themes.registry import theme_registry

THEME_DIR = Path(__file__).parent / 'library' / 'hyper'
TEMPLATES = sorted((THEME_DIR / 'templates').rglob('*.html'))
# The author page is reached only through a product that names an author (the book
# app's data), so its wording is the shared page's; every other page is Hyper's.
SHOP_COPY = [p for p in TEMPLATES if p.name != 'author_detail.html']

HEALTH_CLAIMS = re.compile(
    r'\b(heal|heals|healing|cure|cures|treat|treats|treatment|therapy|therapeutic|'
    r'recovery from|disease|wound|autism|concussion|anti-aging|detox|FDA)\b',
    re.IGNORECASE,
)
OTHER_SHOPS = re.compile(
    r'\b(book|books|bookshop|author|authors|genre|reader|readers|survival|preparedness|'
    r'household|Irving|dot books)\b',
    re.IGNORECASE,
)
# What a template may load from another host: payment and address scripts, the shared
# motion library and the AMP runtime. Never a font host, never an image.
FONT_HOSTS = ('fonts.googleapis.com', 'fonts.gstatic.com', 'use.typekit.net', 'fonts.bunny.net')


def _copy(path: Path) -> str:
    """The text a visitor reads: template tags, comments, styles and scripts removed."""
    text = path.read_text()
    text = re.sub(r'{%\s*comment\s*%}.*?{%\s*endcomment\s*%}', ' ', text, flags=re.S)
    text = re.sub(r'<(style|script)\b.*?</\1>', ' ', text, flags=re.S)
    text = re.sub(r'{#.*?#}', ' ', text, flags=re.S)
    text = re.sub(r'{%.*?%}|{{.*?}}', ' ', text, flags=re.S)
    return re.sub(r'<[^>]+>', ' ', text)


class HyperCopyTests(TestCase):
    def test_no_health_claim(self):
        for path in TEMPLATES:
            with self.subTest(template=str(path.relative_to(THEME_DIR))):
                self.assertIsNone(HEALTH_CLAIMS.search(_copy(path)))

    def test_no_other_shops_words(self):
        for path in SHOP_COPY:
            with self.subTest(template=str(path.relative_to(THEME_DIR))):
                found = OTHER_SHOPS.search(_copy(path))
                self.assertIsNone(found, found and found.group(0))

    def test_no_font_host_and_no_image_from_another_site(self):
        for path in TEMPLATES:
            text = path.read_text()
            with self.subTest(template=str(path.relative_to(THEME_DIR))):
                for host in FONT_HOSTS:
                    self.assertNotIn(host, text)
                self.assertIsNone(re.search(r'<img[^>]+src="https?://', text))


class HyperPageTests(TestCase):
    def setUp(self):
        override = override_settings(MORPHEUS_ACTIVE_THEME='hyper')
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(setattr, theme_registry, '_active_name', theme_registry._active_name)
        theme_registry.set_active('hyper')
        self.chamber = Product.objects.create(
            name='Oxy chamber', slug='oxy-chamber', sku='OXY', status='active',
            price=Money(7777, 'EUR'), is_featured=True,
            category=Category.objects.create(name='Home use', slug='home-use'),
        )  # fmt: skip
        mark(self.chamber, True)
        Metafield.objects.set(self.chamber, namespace='specs', key='pressure', value='1.5 ATA')
        Metafield.objects.set(self.chamber, namespace='specs', key='seats', value='2')

    def set_config(self, **values):
        theme = theme_registry.active
        self.addCleanup(theme.invalidate_config_cache)
        for key, value in values.items():
            theme.set_config(key, value)

    def test_a_product_sold_by_quote_is_never_coming_soon(self):
        Product.objects.filter(pk=self.chamber.pk).update(noindex=True)
        page = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('Price on request', page)
        self.assertIn('Delivery priced in your quote', page)
        self.assertNotIn('Coming soon', page)
        self.assertNotIn('Coming soon', self.client.get('/products/').content.decode())
        mark(self.chamber, False)
        page = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('Coming soon', page)
        self.assertNotIn('class="btn btn-primary" style="height: 48px;" data-pdp-cta', page)

    def test_a_guide_price_stands_beside_the_quote_button(self):
        from plugins.registry import app_registry

        quotes = app_registry.get('quote_requests')
        self.addCleanup(quotes.invalidate_config_cache)
        quotes.set_config('show_prices', True)
        for path in ('/products/oxy-chamber/', '/products/'):
            page = self.client.get(path).content.decode()
            self.assertIn('Guide price', page)
            self.assertIn('7,777', page)
            self.assertNotIn('Price on request', page)
        page = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('data-quote-open', page)
        self.assertNotIn('class="btn btn-primary" style="height: 48px;" data-pdp-cta', page)
        self.assertNotIn('"offers"', page)

    def test_home(self):
        html = self.client.get('/').content.decode()
        self.assertIn('Hyperbaric chambers and recovery equipment, chosen with you.', html)
        self.assertIn('Featured products', html)
        for section in (
            'Three chamber lines',
            'What is inside',
            'Made to your brand',
            'Who makes the chambers',
            'Tested before it ships',
            'Questions buyers ask',
        ):
            self.assertIn(section, html)
        # Four audiences, four custom-build options, and the FAQ opens and closes.
        self.assertEqual(html.count('<li><h3>'), 4)
        self.assertIn('Sports clubs and gyms', html)
        self.assertIn('Your size and layout', html)
        self.assertGreaterEqual(html.count('<details class="hx-faq__item"'), 6)
        # The maker's figures are said to be the maker's.
        self.assertIn('Olive Oxygen', html)
        for cert in ('CE', 'PED', 'ISO', 'UKCA'):
            self.assertIn(f'<li>{cert}</li>', html)
        # Hyper asks for the quote form as a dialog: one on every page.
        self.assertEqual(html.count('<dialog id="quote-dialog"'), 1)
        self.assertIn('Oxy chamber', html)
        self.assertIn('Price on request', html)
        self.assertIn('Pressure: 1.5 ATA', html)  # the card's first two specifications
        self.assertIn('/category/home-use/', html)
        self.assertNotIn('data-fact', html)
        self.assertNotIn('data-whatsapp', html)
        self.assertNotIn('fonts.googleapis.com', html)

    def test_the_facts_band_shows_only_typed_facts(self):
        self.set_config(fact_1_value='12', fact_1_label='Countries delivered to', fact_3_value='')
        html = self.client.get('/').content.decode()
        self.assertEqual(html.count('data-fact'), 1)
        self.assertIn('Countries delivered to', html)

    def test_the_whatsapp_line_only_when_set(self):
        self.set_config(whatsapp_number='+382 67 111 222')
        html = self.client.get('/').content.decode()
        self.assertIn('https://wa.me/38267111222', html)

    def test_the_product_page(self):
        html = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('Price on request', html)
        # A button under the price opens the one dialog, which holds the only form.
        self.assertIn('data-quote-open', html)
        self.assertEqual(html.count('<dialog id="quote-dialog"'), 1)
        self.assertEqual(html.count('action="/quote-request/"'), 1)
        self.assertIn('data-product-specs', html)
        self.assertNotIn('7,777', html)
        self.assertNotIn(f'/cart/add/{self.chamber.pk}/', html)

    def test_a_shop_with_prices_never_speaks_of_a_quote(self):
        """`Request a quote` on every page of a shop that sells at a price sent shoppers to
        ask for what the page already said."""
        self.assertIn('Request a quote', self.client.get('/').content.decode())
        mark(self.chamber, False)
        Category.objects.create(name='Empty', slug='empty')
        Product.objects.filter(pk=self.chamber.pk).update(description='<p>One seat.</p>')
        for path in (
            '/', '/about/', '/contact/', '/shipping/', '/products/', '/products/?q=nothing',
            '/category/home-use/', '/category/empty/', '/products/oxy-chamber/',
        ):  # fmt: skip
            with self.subTest(path=path):
                html = self.client.get(path).content.decode()
                body = re.sub(r'<(style|script)\b.*?</\1>', ' ', html, flags=re.S)
                text = re.sub(r'<[^>]+>', ' ', body)
                self.assertIsNone(re.search(r'\bquot(e|es|ed)\b', text, re.I), path)
                self.assertIn('Ask a question', text)

    def test_the_product_page_sets_the_text_out_in_parts(self):
        from django.core.files.base import ContentFile
        from PIL import Image as Pillow

        from plugins.installed.catalog.models import ProductImage

        mark(self.chamber, False)
        Product.objects.filter(pk=self.chamber.pk).update(
            description=(
                '<p>Opening words.</p><h2>How it runs</h2><p>Air first.</p>'
                '<h2>Questions buyers ask</h2><h3>Is it loud?</h3><p>Quiet.</p>'
                '<h3>Is it heavy?</h3><p>Two people lift it.</p>'
            )
        )
        for n in range(3):
            file = io.BytesIO()
            Pillow.new('RGB', (60, 60), 'white').save(file, 'JPEG')
            ProductImage.objects.create(
                product=self.chamber, alt_text=f'Photo {n}', sort_order=n, is_primary=n == 0,
                image=ContentFile(file.getvalue(), name=f'oxy-{n}.jpg'),
            )  # fmt: skip
        html = self.client.get('/products/oxy-chamber/').content.decode()
        page = html[html.index('class="pdp-page"') :]
        order = [
            page.index(mark_)
            for mark_ in (
                'Opening words.', 'alt="Photo 1"', 'data-product-specs', 'How it runs',
                'alt="Photo 2"', 'id="questions"', '<summary>Is it loud?</summary>',
            )
        ]  # fmt: skip
        self.assertEqual(order, sorted(order))
        self.assertNotIn('alt="Photo 0"', page)
        self.assertEqual(page.count('<details>'), 2)
        # The bar that stays with the reader submits the page's own cart form.
        self.assertIn('id="pdp-cart"', html)
        self.assertIn('form="pdp-cart"', html[html.index('data-pdp-nav') :])
        # The photos beside the text take turns: each frame shows its own, the page holds
        # every one of them once, inert, and the change can be stopped.
        self.assertEqual(page.count('<figure class="pdp-photos" data-part-photos>'), 2)
        inert = page[page.index('<template data-part-pictures>') :]
        inert = inert[: inert.index('</template>')]
        self.assertEqual(re.findall(r'alt="(Photo \d)"', inert), ['Photo 1', 'Photo 2'])
        self.assertIn('aria-label="Pause the pictures"', page)
        ProductImage.objects.get(alt_text='Photo 2').delete()
        page = self.client.get('/products/oxy-chamber/').content.decode()
        self.assertIn('alt="Photo 1"', page)
        self.assertNotIn('data-part-photos>', page)  # one photo has nothing to change with
        self.assertNotIn('data-part-pictures', page)

    def test_a_chamber_page_points_at_the_accessories(self):
        Category.objects.create(name='Accessories', slug='accessories')
        Product.objects.create(
            name='Studio chamber', slug='studio-chamber', sku='STU', status='active',
            price=Money(1, 'EUR'),
            category=Category.objects.create(name='Studio Chambers', slug='studio-chambers'),
        )  # fmt: skip
        html = self.client.get('/products/studio-chamber/').content.decode()
        self.assertIn('data-goes-with', html)
        self.assertIn('href="/category/accessories/"', html[html.index('data-goes-with') :])
        # Not on a product that is no chamber.
        self.assertNotIn(
            'data-goes-with', self.client.get('/products/oxy-chamber/').content.decode()
        )

    def test_the_footer_shows_the_stores_footer_menu(self):
        from django.core.cache import cache

        from plugins.installed.cms.models import Menu, MenuItem
        from plugins.installed.cms.services import forget_menus

        self.addCleanup(cache.clear)
        forget_menus()
        self.assertNotIn('data-footer-menu', self.client.get('/').content.decode())
        menu = Menu.objects.create(key='footer', label='Guides')
        MenuItem.objects.create(
            menu=menu, label='Planning the room', url='/p/before-it-arrives/', order=1
        )
        forget_menus()
        html = self.client.get('/').content.decode()
        column = html[html.index('data-footer-menu') :][:600]
        self.assertIn('Guides', column)
        self.assertIn('href="/p/before-it-arrives/"', column)

    def test_the_other_pages(self):
        for path in ('/products/', '/about/', '/contact/', '/category/home-use/', '/journal/'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_a_cms_page_named_like_another_themes_tool_renders(self):
        from plugins.installed.cms.models import Page

        Page.objects.create(
            title='Calculator', slug='calculator', state='published', body='<p>Ours</p>'
        )
        response = self.client.get('/p/calculator/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Ours', response.content.decode())

    @staticmethod
    def banner(html):
        """The banner's own markup: the page's script names the same markers."""
        start = html.index('data-hero data-slide')
        return html[start : html.index('</section>', start)]

    def test_the_banner_photo_sits_behind_the_words(self):
        html = self.client.get('/').content.decode()
        self.assertIn('data-hero-photo', html)
        self.assertIn('hyper/hero-2000', html)  # the theme's own photo until one is chosen
        self.assertIn('hyper/hero-b-2000', html)  # and its second, which fades in over it
        self.assertIn('hyper/hero-c-2000', html)  # and a third
        self.assertEqual(self.banner(html).count('data-hero-image'), 3)
        self.set_config(hero_image_url='/media/banner.jpg')
        html = self.client.get('/').content.decode()
        self.assertNotIn('hyper/hero-2000', html)
        self.assertNotIn('hyper/hero-b-2000', html)
        self.assertNotIn('hyper/hero-c-2000', html)
        self.assertIn('banner', html)
        # One photo keeps one text, and nothing to switch between.
        self.assertEqual(self.banner(html).count('data-hero-panel'), 1)
        self.assertNotIn('data-hero-controls', self.banner(html))

    def test_each_banner_photo_has_its_own_words(self):
        html = self.client.get('/').content.decode()
        banner = self.banner(html)
        self.assertEqual(banner.count('data-hero-panel'), 3)
        self.assertEqual(banner.count('<h1'), 1)  # the other two are not page titles
        titles = re.findall(r'data-hero-title>([^<]+)<', banner)
        self.assertEqual(len(set(titles)), 3)
        # Every button that points into this page finds its section.
        for target in re.findall(r'href="#([\w-]+)"', banner):
            self.assertIn(f'id="{target}"', html)
        # Without scripts the first text stands alone; the controls appear only with them.
        self.assertEqual(banner.count('hx-hero__panel is-on'), 1)
        self.assertRegex(banner, r'data-hero-controls[^>]* hidden')
        self.assertIn('data-hero-pause', banner)  # moving text can be stopped

    def test_the_home_page_compares_the_lines_and_helps_choose(self):
        html = self.client.get('/').content.decode()
        self.assertIn('id="compare"', html)
        self.assertIn('Compare the three lines', html)
        self.assertEqual(html.count('<th scope="col">'), 3)
        self.assertIn('Figures as published by the maker', html)
        # The chooser: two questions, and every option shown until both are answered.
        self.assertIn('data-fit-results', html)
        # Each option names the answers it suits; the hard-shell line is for one person,
        # so two people are never sent to it.
        suits = dict(re.findall(r'data-fit-result="(\w+)" data-fit-when="([^"]+)"', html))
        self.assertEqual(set(suits), {'soft', 'hard', 'multi'})
        self.assertEqual(suits['hard'].split(), ['one:fixed'])
        self.assertIn('two:fixed', suits['multi'].split())
        self.assertIn('two:move', suits['soft'].split())
        answers = [f'{p}:{r}' for p in ('one', 'two') for r in ('move', 'fixed')] + [
            'more:',
            'more:move',
            'more:fixed',
        ]
        for answer in answers:
            self.assertEqual(sum(answer in when.split() for when in suits.values()), 1, answer)
        self.assertNotIn(
            ' hidden',
            html[
                html.index('data-fit-results') : html.index(
                    '</section>', html.index('data-fit-results')
                )
            ],
        )
        self.assertIn('/category/home-use/', html[html.index('data-fit-result="soft"') :])

    def test_the_home_sections_reveal_as_they_scroll_in(self):
        """Each group of cards is marked for the staggered reveal, and a fact's figure
        for the count-up; the banner's words are marked for their entrance."""
        self.set_config(fact_1_value='12', fact_1_label='Countries delivered to')
        html = self.client.get('/').content.decode()
        self.assertGreaterEqual(html.count('data-reveal-group'), 6)
        self.assertIn('data-count-up', html)
        self.assertIn('hx-hero__in', html)


class HyperMotionTests(TestCase):
    """Movement never hides content from a visitor without scripts, and stops for one
    who asks for less motion."""

    BASE = (THEME_DIR / 'templates' / 'storefront' / 'base.html').read_text()
    HOME = (THEME_DIR / 'templates' / 'storefront' / 'home.html').read_text()

    def test_a_reveal_hides_only_once_scripts_run(self):
        for line in self.BASE.splitlines():
            if '.will-reveal' in line and 'opacity: 0' in line:
                self.assertIn('html.has-motion', line)

    def test_new_movement_is_inside_the_motion_preference(self):
        # Every keyframe animation the home page starts sits in a no-preference block.
        blocks = re.findall(
            r'@media \(prefers-reduced-motion: no-preference\) \{(.*?)\n  \}', self.HOME, flags=re.S
        )
        inside = ' '.join(blocks)
        for name in re.findall(r'animation:\s*(hx-[\w-]+)', self.HOME):
            with self.subTest(animation=name):
                self.assertIn(f'animation: {name}', inside)

    def test_the_stagger_and_count_up_are_wired(self):
        self.assertIn('[data-reveal-group]', self.BASE)
        self.assertIn('[data-count-up]', self.BASE)


class HyperRangeTests(TestCase):
    """The store sells four kinds of equipment, and the home page and the menu show them
    all: until v0.242.0 nine of its seventeen products had three numbered tiles between
    them (owner, 2026-12-26)."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)
        override = override_settings(MORPHEUS_ACTIVE_THEME='hyper')
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(setattr, theme_registry, '_active_name', theme_registry._active_name)
        theme_registry.set_active('hyper')
        for name, slug in (
            ('Accessories', 'accessories'),
            ('Home Chambers', 'home-chambers'),
            ('PEMF', 'pemf'),
            ('Empty line', 'empty-line'),
        ):
            category = Category.objects.create(name=name, slug=slug)
            if slug != 'empty-line':
                Product.objects.create(
                    name=f'{name} one', slug=f'{slug}-one', sku=slug, status='active',
                    price=Money(1, 'EUR'), category=category,
                )  # fmt: skip
        self.html = self.client.get('/').content.decode()

    def test_a_line_past_the_first_eight_categories_still_gets_its_card(self):
        from django.core.cache import cache

        for n in range(9):
            Category.objects.create(name=f'Aa empty {n}', slug=f'aa-empty-{n}')
        cache.clear()
        html = self.client.get('/').content.decode()
        self.assertIn('data-line="pemf"', html)

    def test_the_headline_names_more_than_chambers(self):
        self.assertIn('recovery equipment', self.html[: self.html.index('</h1>')].split('<h1')[1])

    def test_every_line_with_a_product_is_a_card_right_under_the_banner(self):
        lines = re.findall(r'data-line="([\w-]+)"', self.html)
        # Chambers lead; a category with nothing on sale has no card.
        self.assertEqual(lines, ['home-chambers', 'accessories', 'pemf'])
        self.assertLess(self.html.index('data-line='), self.html.index('Who it is for'))
        card = self.html[self.html.index('data-line="pemf"') :][:900]
        self.assertIn(
            'href="/category/pemf/"', self.html[self.html.index('data-line="pemf"') - 200 :][:400]
        )
        self.assertIn('PEMF one', card)
        self.assertIn('1 product', card)
        self.assertIn('href="#range"', self.html)

    def test_with_no_line_to_show_the_banner_leads_to_the_products(self):
        from django.core.cache import cache

        Product.objects.all().delete()
        cache.clear()
        html = self.client.get('/').content.decode()
        self.assertNotIn('href="#range"', html)
        self.assertIn('<a href="/products/" class="btn btn-primary">', html)
        self.assertNotIn('data-lines-menu><a href="/products/">Products</a><span', html)

    def test_the_home_page_plans_a_room_with_every_line(self):
        plans = self.html[self.html.index('id="rooms"') :]
        plans = plans[: plans.index('</section>')]
        self.assertEqual(plans.count('<article'), 3)
        for word in ('chamber', 'panel', 'PEMF', 'ydrogen'):
            self.assertIn(word, plans)

    def test_products_in_the_menu_opens_the_lines(self):
        menu = self.html[self.html.index('data-lines-menu') :]
        menu = menu[: menu.index('</div>')]
        for slug in ('home-chambers', 'accessories', 'pemf'):
            self.assertIn(f'href="/category/{slug}/"', menu)
        self.assertNotIn('empty-line', self.html)
        # The footer and the phone menu list them too.
        self.assertGreaterEqual(self.html.count('href="/category/pemf/"'), 4)


class HyperMenuTests(TestCase):
    """The menu names the catalogue "Products": the store sells accessories beside its
    chambers (owner, 2026-12-20)."""

    BASE = (THEME_DIR / 'templates' / 'storefront' / 'base.html').read_text()

    def test_every_link_to_the_catalogue_says_products(self):
        links = re.findall(r'<a href="/products/">\{% translate "([^"]+)" %\}</a>', self.BASE)
        self.assertEqual(links, ['Products', 'All products'])
        menu = (THEME_DIR / 'templates' / 'storefront' / '_products_menu.html').read_text()
        self.assertIn('_("Products")', menu)
        self.assertNotIn('"Chambers"', self.BASE)
