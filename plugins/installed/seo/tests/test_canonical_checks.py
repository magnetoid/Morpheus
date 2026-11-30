"""A canonical must name a page the store serves (v0.203.0).

A dotbooks product carried a canonical on a route with no such page: the
product left Google's index and its structured data went with it, while its own
address worked. The canonical lived in the product's own column, so clearing
the SEO card's box did not remove it either. These tests hold the three places
that now look: the SEO card's save, GraphQL ``upsertSeoMeta``, and the site
audit for canonicals already stored.
"""

from __future__ import annotations

import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.test import TestCase, override_settings
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.seo.models import Redirect, SeoMeta
from plugins.installed.seo.services import canonicals, site_audit
from plugins.installed.seo.services.panel import panel_context, save_object_seo
from plugins.installed.seo.tests.test_site_audit_claims import (
    HOST,
    _AuditCase,
    _codes,
    _finding,
    _page,
)

BASE = f'https://{HOST}'


def _panel_post(**values) -> dict:
    """What the SEO card posts: every box, as a browser sends them."""
    post = {
        'seo_title': '',
        'seo_description': '',
        'seo_canonical': '',
        'seo_og_title': '',
        'seo_og_description': '',
        'seo_og_image': '',
        'seo_twitter_card': 'summary_large_image',
        'seo_twitter_title': '',
        'seo_twitter_description': '',
        'seo_focus_keyword': '',
        'seo_ai_answer': '',
    }
    post.update(values)
    return post


@override_settings(SITE_BASE_URL=BASE)
class _Case(TestCase):
    def setUp(self):
        cache.clear()
        self.product = Product.objects.create(
            name='Canonical Probe',
            slug='canonical-probe',
            sku='CAN-1',
            price=Money(Decimal('9.00'), 'USD'),
            product_type='simple',
            status='active',
        )
        Redirect.objects.create(from_path='/moved-away/', to_path='/products/canonical-probe/')

    def meta(self) -> SeoMeta | None:
        ct = ContentType.objects.get_for_model(Product)
        return SeoMeta.objects.filter(content_type=ct, object_id=str(self.product.pk)).first()


class ProblemTests(_Case):
    def test_a_working_page_another_site_and_blank_are_fine(self):
        self.assertEqual(canonicals.problem(''), '')
        self.assertEqual(canonicals.problem(f'{BASE}/products/canonical-probe/'), '')
        with patch.object(canonicals, 'fetch') as fetch:
            self.assertEqual(canonicals.problem('https://elsewhere.example/original/'), '')
        fetch.assert_not_called()  # another site's page is the merchant's call

    def test_a_page_that_is_not_there_or_redirects_is_refused(self):
        missing = canonicals.problem(f'{BASE}/p/canonical-probe/')
        self.assertIn('No page answers at /p/canonical-probe/', missing)
        self.assertIn('404', missing)
        moved = canonicals.problem(f'{BASE}/moved-away/')
        self.assertIn('/moved-away/ redirects to', moved)

    def test_an_address_without_a_scheme_is_refused(self):
        self.assertIn('https://', canonicals.problem('/products/canonical-probe/'))
        self.assertIn('https://', canonicals.problem('ftp://testserver/x/'))

    def test_an_answer_the_store_cannot_judge_keeps_the_value(self):
        with patch.object(canonicals, 'fetch', return_value=(403, '')):
            self.assertEqual(canonicals.problem(f'{BASE}/behind-a-firewall/'), '')
        with patch.object(canonicals, 'fetch', return_value=(0, '')):
            self.assertIn('could not be opened', canonicals.problem(f'{BASE}/raises/'))

    def test_the_check_leaves_the_callers_transaction_open(self):
        """It runs inside the save that asked for it. Django's connection clean-up
        on request_finished closes a connection in a transaction (on Postgres that
        rolls the save back), so the check must never fire it."""
        from django.db import connection, transaction

        with (
            transaction.atomic(),
            patch.object(connection, 'close_if_unusable_or_obsolete') as cleanup,
        ):
            self.assertEqual(canonicals.problem(f'{BASE}/products/canonical-probe/'), '')
            self.assertIn('404', canonicals.problem(f'{BASE}/p/canonical-probe/'))
        cleanup.assert_not_called()

    def test_the_check_neither_logs_a_404_nor_counts_a_redirect_hit(self):
        from plugins.installed.seo.models import NotFoundLog

        canonicals.problem(f'{BASE}/p/canonical-probe/')
        canonicals.problem(f'{BASE}/moved-away/')
        self.assertFalse(NotFoundLog.objects.filter(path='/p/canonical-probe/').exists())
        self.assertEqual(Redirect.objects.get(from_path='/moved-away/').hit_count, 0)


class PanelSaveTests(_Case):
    def test_a_canonical_that_names_no_page_is_not_saved_and_the_card_says_why(self):
        save_object_seo(
            self.product,
            _panel_post(seo_title='Kept', seo_canonical=f'{BASE}/p/canonical-probe/'),
        )
        meta = self.meta()
        self.assertEqual(meta.title, 'Kept')  # the rest of the card still saves
        self.assertEqual(meta.canonical_url, '')
        ctx = panel_context(self.product)
        refused = ctx['seo_canonical_refused']
        self.assertEqual(refused['value'], f'{BASE}/p/canonical-probe/')
        self.assertIn('No page answers', refused['reason'])

    def test_a_working_canonical_saves_and_clears_the_note(self):
        save_object_seo(self.product, _panel_post(seo_canonical=f'{BASE}/p/canonical-probe/'))
        save_object_seo(
            self.product, _panel_post(seo_canonical=f'{BASE}/products/canonical-probe/')
        )
        meta = self.meta()
        self.assertEqual(meta.canonical_url, f'{BASE}/products/canonical-probe/')
        self.assertIsNone(panel_context(self.product)['seo_canonical_refused'])

    def test_an_unchanged_canonical_is_not_fetched_again(self):
        """A save that touches only the title never waits on a fetch, nor trips over
        a value stored before the check existed."""
        Product.objects.filter(pk=self.product.pk).update(canonical_url=f'{BASE}/p/old/')
        self.product.refresh_from_db()
        with patch.object(canonicals, 'fetch') as fetch:
            save_object_seo(
                self.product, _panel_post(seo_title='New', seo_canonical=f'{BASE}/p/old/')
            )
        fetch.assert_not_called()
        self.assertEqual(self.meta().canonical_url, f'{BASE}/p/old/')

    def test_clearing_the_box_clears_the_products_own_column(self):
        """The dotbooks case: the broken canonical was the product's own column,
        which the card shows when its row holds nothing."""
        Product.objects.filter(pk=self.product.pk).update(
            canonical_url=f'{BASE}/p/canonical-probe/', meta_title='Old title'
        )
        self.product.refresh_from_db()
        ctx = panel_context(self.product)
        self.assertEqual(ctx['seo']['canonical_url'], f'{BASE}/p/canonical-probe/')
        save_object_seo(self.product, _panel_post(seo_title='', seo_canonical=''))
        self.product.refresh_from_db()
        self.assertEqual(self.product.canonical_url, '')
        self.assertEqual(self.product.meta_title, '')
        self.assertEqual(panel_context(self.product)['seo']['canonical_url'], '')

    def test_a_box_the_form_did_not_send_clears_nothing(self):
        Product.objects.filter(pk=self.product.pk).update(og_title='Shared title')
        self.product.refresh_from_db()
        save_object_seo(self.product, {'seo_title': 'Only the title'})
        self.product.refresh_from_db()
        self.assertEqual(self.product.og_title, 'Shared title')

    def test_a_refused_canonical_never_clears_the_column(self):
        Product.objects.filter(pk=self.product.pk).update(
            canonical_url=f'{BASE}/products/canonical-probe/'
        )
        self.product.refresh_from_db()
        save_object_seo(self.product, _panel_post(seo_canonical=f'{BASE}/p/nowhere/'))
        self.product.refresh_from_db()
        self.assertEqual(self.product.canonical_url, f'{BASE}/products/canonical-probe/')


class GraphQLTests(_Case):
    def setUp(self):
        super().setUp()
        staff = get_user_model().objects.create_superuser(
            username='canon', email='canon@example.com', password='x'
        )
        self.client.force_login(staff)

    def upsert(self, canonical: str) -> dict:
        query = (
            'mutation($c: String!, $id: String!) { upsertSeoMeta(input: {targetApp: "catalog", '
            'targetModel: "product", targetId: $id, canonicalUrl: $c}) { success message } }'
        )
        resp = self.client.post(
            '/graphql/',
            data=json.dumps(
                {'query': query, 'variables': {'c': canonical, 'id': str(self.product.pk)}}
            ),
            content_type='application/json',
        )
        body = resp.json()
        self.assertNotIn('errors', body, body)
        return body['data']['upsertSeoMeta']

    def test_a_canonical_that_names_no_page_is_refused_with_the_reason(self):
        out = self.upsert(f'{BASE}/p/canonical-probe/')
        self.assertFalse(out['success'])
        self.assertIn('canonical_url: No page answers', out['message'])
        # A product gets an autofilled row when it is created; it stays as it was.
        meta = self.meta()
        self.assertEqual(meta.canonical_url if meta else '', '')

    def test_a_working_canonical_is_stored(self):
        out = self.upsert(f'{BASE}/products/canonical-probe/')
        self.assertTrue(out['success'], out)
        self.assertEqual(self.meta().canonical_url, f'{BASE}/products/canonical-probe/')


class AuditTests(_AuditCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Redirect.objects.create(from_path='/moved-away/', to_path='/products/claim-probe/')

    def test_a_stored_canonical_that_names_no_page_or_a_redirect_is_reported(self):
        def canonical(path):
            return _page(head=f'<link rel="canonical" href="{BASE}{path}">')

        report = self.audit(
            {
                '/a/': canonical('/p/nowhere/'),
                '/b/': canonical('/moved-away/'),
                '/c/': canonical('/c/'),
                '/d/': _page(head='<link rel="canonical" href="https://elsewhere.example/x/">'),
                '/e/': canonical('/products/claim-probe/'),
                '/products/claim-probe/': None,
            }
        )
        broken = _finding(report, 'canonical_broken')
        self.assertIsNotNone(broken, _codes(report))
        self.assertEqual(broken['severity'], site_audit.CRITICAL)
        self.assertEqual(broken['examples'], ['/a/ names /p/nowhere/ (not found)'])
        moved = _finding(report, 'canonical_redirects')
        self.assertIsNotNone(moved, _codes(report))
        self.assertEqual(
            moved['examples'], ['/b/ names /moved-away/, which redirects to /products/claim-probe/']
        )
        self.assertEqual(report['checks']['canonical_fetches'], 2)
