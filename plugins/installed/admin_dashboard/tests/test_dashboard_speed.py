"""The dashboard's server work, done once per request (v0.204.2).

Measured on a local copy, a dashboard page spent about 40% of its time reading
and compiling its templates from disk: naming the loaders in settings switches
off the cache Django otherwise adds. The product editor also ran every context
processor once per contributed card (six times a page), and every page read the
store settings row up to eight times.
"""

from __future__ import annotations

import copy
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.template.loader import get_template
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from djmoney.money import Money

from plugins.installed.catalog.models import Product

CALLS: list[str] = []
_PROCESSOR = f'{__name__}.counting_processor'


def counting_processor(request):
    CALLS.append(request.path)
    return {}


def _templates_with_counter():
    cfg = copy.deepcopy(settings.TEMPLATES)
    opts = cfg[0]['OPTIONS']
    opts['context_processors'] = [*opts['context_processors'], _PROCESSOR]
    return cfg


class TemplateCacheTests(SimpleTestCase):
    def test_a_template_is_compiled_once_per_process(self):
        first = get_template('admin_dashboard/base.html').template
        self.assertIs(get_template('admin_dashboard/base.html').template, first)

    def test_each_theme_keeps_its_own_compiled_templates(self):
        # Both themes ship this template; the cache must not hand one theme's
        # copy to the other when the store switches theme while running.
        from themes.registry import theme_registry

        self.addCleanup(setattr, theme_registry, '_active_name', theme_registry._active_name)
        origins = {}
        for theme in ('dot_books', 'montenegro'):
            theme_registry._active_name = theme
            origins[theme] = get_template('storefront/_breadcrumb_trail.html').origin.name
        self.assertIn('/themes/library/dot_books/', origins['dot_books'])
        self.assertIn('/themes/library/montenegro/', origins['montenegro'])


class ProcessorContextTests(TestCase):
    def test_cards_get_what_a_request_context_would_give_them(self):
        from django.contrib.auth.models import AnonymousUser

        from plugins.installed.admin_dashboard.views_split._shared import processor_context

        request = RequestFactory().get('/dashboard/')
        request.user = AnonymousUser()
        request.session = {}
        ctx = processor_context(request)
        for key in ('request', 'user', 'csrf_token', 'csp_nonce', 'STORE_NAME'):
            self.assertIn(key, ctx)


class ProductEditorTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username='speed', email='speed@example.com', password='x', is_staff=True
        )
        self.client.force_login(user)
        self.product = Product.objects.create(
            name='Item',
            slug='item',
            sku='SKU-1',
            status='active',
            price=Money(Decimal('9.00'), 'USD'),
        )
        CALLS.clear()

    @override_settings(TEMPLATES=_templates_with_counter())
    def test_the_context_processors_run_once_for_all_cards(self):
        path = f'/dashboard/products/{self.product.pk}/'
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        # Once for the cards, once for the page; it was once per card.
        self.assertEqual(CALLS.count(path), 2)
        # The cards are still there (inventory's Stock card among them).
        self.assertContains(response, 'Stock')
