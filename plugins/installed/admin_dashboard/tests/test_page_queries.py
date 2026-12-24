"""Dashboard pages whose cost grew with the store (v0.231.1).

Timed on a seeded store: the OpenAI shopping overview read each product's custom
fields and photo one product at a time (0.6 s for 88 products, several seconds on
a catalogue of 860), the SEO audit loaded each row's product on its own, and the
traffic report's new-vs-returning count searched visits by visitor with no index
that starts with the visitor (196 ms for 3,558 visits, 4 ms with one). A page's
query count must not grow with the number of rows it shows.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from djmoney.money import Money

from plugins.installed.catalog.models import Product, ProductImage


def _product(i):
    p = Product.objects.create(
        name=f'Query probe {i}',
        slug=f'query-probe-{i}',
        sku=f'QP-{i}',
        price=Money(Decimal('10.00'), 'USD'),
        status='active',
        product_type='simple',
    )
    ProductImage.objects.create(product=p, image=f'products/qp-{i}.jpg', is_primary=True)
    return p


class _Counted(TestCase):
    def queries(self, fn) -> int:
        with CaptureQueriesContext(connection) as ctx:
            fn()
        return len(ctx.captured_queries)


class OpenAIFeedTests(_Counted):
    def setUp(self):
        from plugins.registry import app_registry

        plugin = app_registry.get('openai_shopping')
        before = plugin.get_config_value('enabled', None)
        plugin.set_config('enabled', True)
        self.addCleanup(plugin.set_config, 'enabled', before)

    def test_building_the_feed_costs_the_same_for_three_products_or_twelve(self):
        from plugins.installed.metafields.models import Metafield
        from plugins.installed.openai_shopping.feed import build_rows

        def add(n, start):
            for i in range(start, start + n):
                p = _product(i)
                Metafield.objects.set(p, namespace='openai', key='brand', value=f'Maker {i}')

        add(3, 0)
        small = self.queries(build_rows)
        add(9, 100)
        rows = build_rows()
        # One stock total per product is left (inventory sums each product's
        # warehouses); everything else is read once for the whole feed.
        self.assertLessEqual(self.queries(build_rows) - small, 9)
        # The prefetched values are the ones the feed uses.
        self.assertIn('Maker 104', {r.get('brand') for r in rows})
        self.assertTrue(all(r['image_url'] for r in rows))


class SeoAuditPageTests(_Counted):
    def setUp(self):
        owner = get_user_model().objects.create_user(
            username='qp-owner',
            email='qp@example.test',
            password='x',
            is_staff=True,
            is_superuser=True,
        )
        self.client.force_login(owner)

    def _audit(self, n, start):
        from plugins.installed.seo.models import SeoAuditResult

        ct = ContentType.objects.get_for_model(Product)
        for i in range(start, start + n):
            p = _product(i)
            SeoAuditResult.objects.update_or_create(
                content_type=ct, object_id=str(p.pk), defaults={'score': 40, 'issues': []}
            )

    def test_the_audit_page_costs_the_same_for_two_rows_or_ten(self):
        self.client.get('/dashboard/seo/audit/')
        self._audit(2, 0)
        self.client.get('/dashboard/seo/audit/')
        small = self.queries(lambda: self.client.get('/dashboard/seo/audit/'))
        self._audit(8, 100)
        resp = self.client.get('/dashboard/seo/audit/')
        self.assertContains(resp, 'query-probe-107')  # each row still links its product
        # Eight more rows must cost no more queries. Allow two: an app's settings cache
        # re-reads its row every few seconds (`config_fresh_s`), and on a slow runner
        # that read can land in the second request (CI read 25 != 26).
        self.assertLessEqual(
            self.queries(lambda: self.client.get('/dashboard/seo/audit/')), small + 2
        )


class VisitIndexTests(TestCase):
    def test_visits_have_an_index_that_starts_with_the_visitor(self):
        from plugins.installed.analytics.models import AnalyticsVisit

        firsts = [tuple(ix.fields[:2]) for ix in AnalyticsVisit._meta.indexes]
        self.assertIn(('visitor', 'day'), firsts)


class JoinedBookTests(TestCase):
    """The feed's batch shortcut never serves book details remembered from earlier."""

    def test_book_details_read_outside_a_batch_are_fresh(self):
        from plugins.installed.book_product import compat
        from plugins.installed.book_product.models import BookProduct

        p = _product(900)
        BookProduct.objects.update_or_create(product=p, defaults={'author': 'First'})
        p.book  # noqa: B018 — remember the details on this instance
        BookProduct.objects.filter(product=p).update(author='Second')
        self.assertEqual(compat.book_attrs(p)['author'], 'Second')
