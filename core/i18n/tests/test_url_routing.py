"""Phase 1b storefront language routing (ADR 0022): core language unprefixed,
other languages /<code>/-prefixed; dashboard/api stay UNprefixed.

Verified via URL resolution (no browser): proves the storefront is reachable at
both `/` and `/fr/`, and that chrome surfaces are NOT language-routed.
"""

from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import Resolver404, resolve, reverse
from django.utils import translation


class StorefrontLanguageRoutingTests(SimpleTestCase):
    """LocaleMiddleware activates the language from the URL prefix before
    resolution; these tests mirror that with translation.override()."""

    def test_core_language_storefront_unprefixed(self):
        self.assertEqual(resolve('/').view_name, 'storefront:home')

    def test_prefixed_language_resolves_storefront(self):
        with translation.override('fr'):
            self.assertEqual(resolve('/fr/').view_name, 'storefront:home')
            self.assertEqual(resolve('/fr/cart/').view_name, 'storefront:cart')

    def test_reverse_prefixes_non_core_language_only(self):
        # Internal links auto-prefix per active language (so /fr/ persists while
        # browsing); the core language stays unprefixed.
        with translation.override('fr'):
            self.assertEqual(reverse('storefront:home'), '/fr/')
        with translation.override('en'):
            self.assertEqual(reverse('storefront:home'), '/')

    def test_dashboard_not_language_prefixed(self):
        # /dashboard/ resolves (chrome, unprefixed)…
        self.assertTrue(resolve('/dashboard/'))
        # …but a language-prefixed dashboard path must NOT resolve — chrome is
        # outside i18n_patterns.
        with translation.override('fr'), self.assertRaises(Resolver404):
            resolve('/fr/dashboard/')

    def test_healthz_unaffected(self):
        self.assertEqual(resolve('/healthz').func.__name__, '_healthz')

    def test_set_language_view_mounted(self):
        self.assertTrue(resolve('/i18n/setlang/'))


@override_settings(LANGUAGES=[('en', 'English'), ('fr', 'Français')])
class RequestStackSmokeTests(TestCase):
    """Full middleware stack (incl. LocaleMiddleware) doesn't break normal
    traffic, and the language switcher's set_language endpoint works."""

    def setUp(self):
        self.c = Client()

    def test_healthz_ok(self):
        self.assertEqual(self.c.get('/healthz').status_code, 200)

    def test_dashboard_reachable_not_500(self):
        # Chrome page through the full stack — anonymous → redirect to login,
        # never a 500 (LocaleMiddleware must not choke on unprefixed chrome).
        self.assertIn(self.c.get('/dashboard/').status_code, (200, 302))

    def test_set_language_redirects(self):
        resp = self.c.post('/i18n/setlang/', {'language': 'fr', 'next': '/'})
        self.assertEqual(resp.status_code, 302)
        # Switching to a non-core language points at the /fr/-prefixed path.
        self.assertTrue(resp['Location'].startswith('/fr'))

    def test_the_switcher_leaves_a_prefixed_page(self):
        # It used to answer with the page the visitor was already on.
        for page, expected in (
            ('/fr/', '/'),
            ('/fr/cart/', '/cart/'),
            ('/fr/cart/?a=1', '/cart/?a=1'),
        ):
            resp = self.c.post('/i18n/setlang/', {'language': 'en', 'next': page})
            self.assertEqual(resp['Location'], expected)

    def test_the_switcher_reads_the_referring_page_when_next_is_missing(self):
        resp = self.c.post(
            '/i18n/setlang/', {'language': 'en'}, headers={'referer': 'http://testserver/fr/cart/'}
        )
        self.assertEqual(resp['Location'], 'http://testserver/cart/')

    def test_the_switcher_never_leaves_the_store(self):
        for page in ('https://evil.example/fr/', '//evil.example/fr/', 'http://[bad'):
            resp = self.c.post('/i18n/setlang/', {'language': 'en', 'next': page})
            self.assertEqual(resp['Location'], '/')

    def test_a_page_missing_from_the_chosen_language_names_another(self):
        form = {'next': '/cart/', 'next_languages': 'en', 'next_otherwise': '/products/'}
        resp = self.c.post('/i18n/setlang/', {**form, 'language': 'fr'})
        self.assertEqual(resp['Location'], '/fr/products/')
        resp = self.c.post('/i18n/setlang/', {**form, 'language': 'en'})
        self.assertEqual(resp['Location'], '/cart/')
        away = {**form, 'next_otherwise': 'https://evil.example/', 'language': 'fr'}
        self.assertEqual(self.c.post('/i18n/setlang/', away)['Location'], '/fr/')
