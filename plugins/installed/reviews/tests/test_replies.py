"""The shop's reply to a review: written in the dashboard or by Linda, shown under the review."""

from __future__ import annotations

from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product, Review
from plugins.registry import app_registry


class _Case(TestCase):
    def setUp(self):
        cache.clear()
        users = get_user_model().objects
        self.product = Product.objects.create(
            name='Lamp', slug='lamp', sku='LAMP', price=Money(9, 'USD'), status='active'
        )
        self.review = Review.objects.create(
            product=self.product,
            customer=users.create_user(
                username='buyer', email='buyer@example.com', password='x-Pass-123'
            ),
            rating=2,
            body='The lamp hums.',
            is_approved=True,
        )
        self.staff = users.create_user(
            username='staff', email='staff@example.com', password='x-Pass-123', is_staff=True
        )

    def _respond(self, body):
        return self.client.post(f'/dashboard/reviews/{self.review.pk}/respond/', {'body': body})


class ReplyTests(_Case):
    def test_a_reply_shows_under_the_review_at_once(self):
        self.assertNotContains(self.client.get('/products/lamp/'), 'data-review-reply')
        self.client.force_login(self.staff)
        self._respond('Sorry! <b>A new one</b> is on its way.')
        self.client.logout()
        page = self.client.get('/products/lamp/')
        self.assertContains(page, 'data-review-reply', count=1)
        self.assertContains(page, 'Sorry! &lt;b&gt;A new one&lt;/b&gt; is on its way.')

    def test_replies_leave_with_the_app(self):
        Review.objects.filter(pk=self.review.pk).update(merchant_reply='Thanks')
        self.assertContains(self.client.get('/products/lamp/'), 'data-review-reply')
        cache.clear()
        app_registry._active.discard('reviews')
        self.addCleanup(app_registry._active.add, 'reviews')
        page = self.client.get('/products/lamp/')
        self.assertContains(page, 'The lamp hums.')
        self.assertNotContains(page, 'data-review-reply')

    def test_an_empty_reply_removes_it(self):
        self.client.force_login(self.staff)
        self._respond('Thanks')
        self.review.refresh_from_db()
        self.assertIsNotNone(self.review.merchant_reply_at)
        self._respond('  ')
        self.review.refresh_from_db()
        self.assertEqual((self.review.merchant_reply, self.review.merchant_reply_at), ('', None))

    def test_the_moderation_page_shows_the_reply(self):
        self.client.force_login(self.staff)
        self._respond('Thanks for telling us.')
        self.assertContains(self.client.get('/dashboard/reviews/'), 'Thanks for telling us.')

    def test_only_staff_may_reply(self):
        self._respond('Hello')
        self.client.force_login(self.review.customer)
        self._respond('Hello')
        self.review.refresh_from_db()
        self.assertEqual(self.review.merchant_reply, '')

    def test_lindas_tool(self):
        from plugins.installed.reviews.agent_tools import reviews_reply_tool

        self.assertTrue(reviews_reply_tool.requires_approval)
        reviews_reply_tool.invoke({'review_id': str(self.review.pk), 'reply': 'Thanks'})
        self.review.refresh_from_db()
        self.assertEqual(self.review.merchant_reply, 'Thanks')


class EarlierRepliesTests(_Case):
    def test_replies_kept_as_custom_fields_are_copied(self):
        from plugins.installed.metafields.models import Metafield

        for key, value in (
            ('merchant_reply', 'We fixed it.'),
            ('merchant_reply_at', '2026-10-01T10:00:00+00:00'),
        ):
            Metafield.objects.set(self.review, namespace='reviews', key=key, value=value)
        migration = import_module('plugins.installed.catalog.migrations.0024_copy_review_replies')
        migration.copy_replies(apps, SimpleNamespace(connection=connection))
        self.review.refresh_from_db()
        self.assertEqual(self.review.merchant_reply, 'We fixed it.')
        self.assertEqual(self.review.merchant_reply_at.isoformat(), '2026-10-01T10:00:00+00:00')
