"""Every story surface belongs to this app: the cards, the sitemap entries and the links to
them come with it and leave with it (v0.205.1)."""

from __future__ import annotations

from decimal import Decimal

from django.core.cache import cache
from django.template import Context, Template
from django.test import TestCase
from djmoney.money import Money

from plugins.installed.catalog.models import Product
from plugins.installed.webstories.models import MIN_INDEXABLE_PAGES, WebStory
from plugins.installed.webstories.tests.test_story_render import _story_paths
from plugins.registry import app_registry

BLOCK = 'storefront/blocks/_webstory_embed.html'


class StoryOwnershipTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.product = Product.objects.create(
            name='Owned', slug='owned', sku='OWN', status='active',
            price=Money(Decimal('9.00'), 'USD'),
        )  # fmt: skip
        self.story, _ = WebStory.objects.update_or_create(
            product=self.product,
            defaults={
                'is_published': True,
                'panels': [{'title': 'A'}] * MIN_INDEXABLE_PAGES,
            },
        )

    def _switch_off(self):
        app_registry._active.discard('webstories')
        self.addCleanup(app_registry._active.add, 'webstories')

    def _card(self, product) -> str:
        source = '{% include "' + BLOCK + '" %}'
        return Template(source).render(Context({'product': product}))

    def test_the_card_needs_only_the_product(self):
        # A product page passes GraphQL's dict, a booking page the row itself.
        for product in ({'slug': 'owned', 'name': 'Owned'}, self.product):
            self.assertIn('href="/story/owned/"', self._card(product))

    def test_no_card_without_a_story_to_show(self):
        for product in (None, {}, {'slug': 'other'}):
            self.assertNotIn('<amp-story-player', self._card(product))
        for field, value in (('panels', []), ('is_published', False)):
            WebStory.objects.filter(pk=self.story.pk).update(**{field: value})
            self.assertNotIn('<amp-story-player', self._card(self.product))

    def test_the_product_page_shows_the_card(self):
        self.assertIn('href="/story/owned/"', self.client.get('/products/owned/').content.decode())

    def test_the_sitemap_entries_leave_with_the_app(self):
        self.assertEqual(_story_paths(), ['/story/owned/'])
        self._switch_off()
        self.assertEqual(_story_paths(), [])

    def test_the_footer_link_leaves_with_the_app(self):
        self.assertIn('href="/stories/"', self.client.get('/about/').content.decode())
        self._switch_off()
        cache.clear()
        self.assertNotIn('href="/stories/"', self.client.get('/about/').content.decode())
