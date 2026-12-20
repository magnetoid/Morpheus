"""The shop's staff bar names the page's editor and says whether its SEO is good.

`{% staff_bar_items %}` (core) fires STOREFRONT_STAFF_BAR; the app that owns the
page's object answers with "Edit this …", and seo adds a menu built from the
head the page rendered (seo/staff_bar.py).
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from djmoney.money import Money

from core.head import HeadDocument
from plugins.installed.seo.staff_bar import checks


def _staff():
    return get_user_model().objects.create_user(
        username='staff', email='staff@example.test', password='x', is_staff=True
    )


class StaffBarPageTests(TestCase):
    def setUp(self):
        cache.clear()
        from plugins.installed.catalog.models import Category, Product

        self.category = Category.objects.create(name='Water filters', slug='water-filters')
        self.product = Product.objects.create(
            name='Pocket water filter',
            slug='pocket-water-filter',
            sku='PWF-1',
            price=Money(Decimal('12.00'), 'USD'),
            product_type='simple',
            status='active',
            category=self.category,
        )

    def test_a_shopper_sees_no_bar(self):
        body = self.client.get(f'/category/{self.category.slug}/').content.decode()
        self.assertNotIn('staff-bar-menu', body)
        self.assertNotIn('staff-bar-edit', body)

    def test_staff_get_the_editor_and_the_seo_menu_on_a_category(self):
        self.client.force_login(_staff())
        response = self.client.get(f'/category/{self.category.slug}/')
        body = response.content.decode()
        self.assertIn('staff-bar-edit', body)
        self.assertIn(f'/dashboard/categories/{self.category.pk}/edit/', body)
        self.assertIn('staff-bar-menu', body)
        self.assertIn('SEO overview', body)
        self.assertNotIn('&amp;#10003;', body)
        self.assertNotIn('public', response.get('Cache-Control', ''))

    def test_staff_get_the_product_editor_on_a_product(self):
        self.client.force_login(_staff())
        body = self.client.get(f'/products/{self.product.slug}/').content.decode()
        self.assertIn(f'/dashboard/products/{self.product.pk}/', body)
        self.assertIn('Inspect this page', body)


class StaffBarObjectTests(TestCase):
    """The editor link comes from the app that owns the object, even when the view
    names none."""

    def test_a_vendor_names_its_editor(self):
        from core.hooks import MorpheusEvents, hook_registry
        from plugins.installed.catalog.models import Vendor

        vendor = Vendor.objects.create(name='North Shop', slug='north-shop')
        items = hook_registry.filter(MorpheusEvents.STOREFRONT_STAFF_BAR, [], obj=vendor)
        edit = [i for i in items if i['kind'] == 'edit']
        self.assertEqual(edit[0]['label'], 'Edit this vendor')
        self.assertIn(str(vendor.pk), edit[0]['url'])

    def test_pages_with_no_record_name_where_they_are_edited(self):
        """A page that shows no single record still says where staff change it: the
        product list leads to Products, the journal to its articles, and the
        shop's own pages (home, about, contact, delivery) to the theme's settings."""
        from unittest import mock

        from themes.registry import theme_registry

        self.client.force_login(_staff())
        wanted = {
            '/products/': '/dashboard/products/',
            '/journal/': '/dashboard/apps/cms/pages/',
            '/': '/dashboard/apps/storefront/theme/',
            '/about/': '/dashboard/apps/storefront/theme/',
            '/contact/': '/dashboard/apps/storefront/theme/',
            '/shipping/': '/dashboard/apps/storefront/theme/',
        }
        schema = {'type': 'object', 'properties': {'tagline': {'type': 'string'}}}
        with mock.patch.object(theme_registry.active, 'get_config_schema', return_value=schema):
            for page, editor in wanted.items():
                with self.subTest(page=page):
                    body = self.client.get(page).content.decode()
                    self.assertEqual(body.count('class="staff-bar-edit"'), 1)
                    self.assertIn(f'class="staff-bar-edit" href="{editor}"', body)

    def test_a_theme_with_no_settings_offers_no_theme_link(self):
        from unittest import mock

        from themes.registry import theme_registry

        self.client.force_login(_staff())
        with mock.patch.object(theme_registry.active, 'get_config_schema', return_value={}):
            self.assertNotIn('class="staff-bar-edit"', self.client.get('/about/').content.decode())

    def test_the_cart_names_no_editor(self):
        self.client.force_login(_staff())
        self.assertNotIn('class="staff-bar-edit"', self.client.get('/cart/').content.decode())

    def test_a_link_the_view_named_wins(self):
        from core.hooks import MorpheusEvents, hook_registry
        from plugins.installed.catalog.models import Category

        category = Category.objects.create(name='Tea', slug='tea')
        named = [{'kind': 'edit', 'label': 'Edit this genre', 'url': '/dashboard/x/'}]
        items = hook_registry.filter(MorpheusEvents.STOREFRONT_STAFF_BAR, named, obj=category)
        self.assertEqual([i for i in items if i['kind'] == 'edit'], named)


class SeoChecksTests(TestCase):
    def _head(self, **kw):
        doc = HeadDocument(path='/x/')
        doc.set_title(kw.get('title', 'A title that is long enough to be good here'))
        doc.meta(
            kw.get(
                'description',
                'A description long enough to be read whole in a search result, '
                'and short enough not to be cut off.',
            ),
            name='description',
        )
        doc.meta(kw.get('robots', 'index, follow'), name='robots')
        doc.link('canonical', kw.get('canonical', 'https://shop.test/x/'))
        doc.meta(kw.get('image', 'https://shop.test/a.jpg'), property='og:image')
        doc.jsonld({'@graph': [{'@type': 'Product'}, {'@type': 'BreadcrumbList'}]})
        return doc

    def test_a_good_page_passes_every_check(self):
        lines = checks(self._head(), '/x/')
        self.assertTrue(all(line['ok'] for line in lines), lines)
        self.assertIn('Structured data: Product, BreadcrumbList', [line['text'] for line in lines])

    def test_problems_are_named(self):
        lines = checks(
            self._head(title='Short', description='', canonical='https://shop.test/y/', image=''),
            '/x/',
        )
        texts = [line['text'] for line in lines if not line['ok']]
        self.assertIn('Title is 5 characters (best 30–60)', texts)
        self.assertIn('No description', texts)
        self.assertIn('Canonical names another page: /y/', texts)
        self.assertIn('No share image', texts)

    @override_settings(LANGUAGES=[('en', 'English'), ('sr', 'Srpski')])
    def test_an_untranslated_copy_may_name_the_original(self):
        # /sr/x/ of an object with no Serbian text names /x/ on purpose.
        lines = checks(self._head(), '/sr/x/')
        self.assertIn({'ok': True, 'text': 'Canonical names this page'}, lines)

    def test_noindex_is_reported(self):
        lines = checks(self._head(robots='noindex, follow'), '/x/')
        self.assertIn({'ok': False, 'text': 'Hidden from search (noindex)'}, lines)

    @override_settings(LANGUAGES=[('en', 'English'), ('sr', 'Srpski')])
    def test_a_translated_page_is_inspected_by_its_own_address(self):
        # The inspector reads the first segment as the kind of page, so /sr/ is left off.
        from types import SimpleNamespace

        from plugins.installed.seo.staff_bar import on_staff_bar

        items = on_staff_bar([], request=SimpleNamespace(path='/sr/products/x/'), head=self._head())
        urls = [link['url'] for link in items[-1]['links']]
        self.assertIn('/dashboard/seo/inspect/?slug=/products/x/', urls)
