"""The merchant's control of one product's story (v0.206.0)."""

from __future__ import annotations

import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.http import QueryDict
from django.test import TestCase, override_settings

from morpheus.core import ToolError
from plugins.installed.catalog.models import Product, ProductImage
from plugins.installed.webstories.agent_tools import webstories_get_tool, webstories_set_tool
from plugins.installed.webstories.controls import save_from_form
from plugins.installed.webstories.models import WebStory
from plugins.installed.webstories.tests.test_story_ownership import _story_paths
from plugins.installed.webstories.tests.test_story_page import _png

_MEDIA = tempfile.mkdtemp(prefix='webstories-controls-')


@override_settings(MEDIA_ROOT=_MEDIA)
class StoryControlTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.addClassCleanup(shutil.rmtree, _MEDIA, ignore_errors=True)

    def setUp(self):
        self.product = Product.objects.create(
            name='A Tale', slug='a-tale', sku='T', status='active', price=5,
            short_description='<p>The opening line of it all.</p>',
            description='<ul><li>First point</li><li>Second point</li></ul><p>A detail here.</p>',
        )  # fmt: skip
        image = ProductImage(product=self.product, is_primary=True, sort_order=0)
        image.image.save('t.png', ContentFile(_png().read()), save=True)

    @property
    def story(self):
        return WebStory.objects.get(product=self.product)

    def _kinds(self):
        return [p['kind'] for p in self.story.panels]

    def _post(self, *, keep=None, texts=None, off=()):
        keys = self._kinds()
        q = QueryDict(mutable=True)
        q.update({'webstory_submitted': '1'})
        q.update({k: 'on' for k in ('webstory_shown', 'webstory_in_search') if k not in off})
        q.setlist('webstory_page', keys)
        q.setlist('webstory_keep', keys if keep is None else keep)
        for key, text in (texts or {}).items():
            q[f'webstory_text_{key}'] = text
        save_from_form(self.product, q)

    def test_hiding_one_story_survives_the_next_rebuild(self):
        self._post(off=('webstory_shown',))
        self.product.save()
        self.assertFalse(self.story.is_published)
        self.assertEqual(self.client.get('/story/a-tale/').status_code, 404)
        self._post()
        self.assertEqual(self.client.get('/story/a-tale/').status_code, 200)

    def test_one_story_out_of_search(self):
        self.assertEqual(_story_paths(), ['/story/a-tale/'])
        self._post(off=('webstory_in_search',))
        self.assertEqual(_story_paths(), [])
        self.assertContains(self.client.get('/story/a-tale/'), 'noindex')

    def test_a_page_left_out_and_put_back(self):
        kinds = self._kinds()
        self.assertIn('points', kinds)
        self._post(keep=[k for k in kinds if k != 'points'])
        self.product.save()
        self.assertEqual(self._kinds(), [k for k in kinds if k != 'points'])
        webstories_set_tool.handler(slug='a-tale', show_pages=['points'])
        self.assertEqual(self._kinds(), kinds)

    def test_the_cover_and_the_last_page_always_stay(self):
        self._post(keep=[])
        self.assertEqual(self._kinds(), ['cover', 'cta'])

    def test_own_words_survive_a_rebuild_and_can_be_cleared(self):
        self._post(texts={'lead': 'My own <b>words</b>', 'points': 'One\r\n\r\nTwo'})
        self.product.save()
        page = self.client.get('/story/a-tale/').content.decode()
        self.assertIn('My own', page)
        self.assertNotIn('<b>words', page)
        points = next(p for p in self.story.panels if p['kind'] == 'points')
        self.assertEqual(points['points'], ['One', 'Two'])
        self._post(texts={'lead': '', 'points': ''})
        self.assertIsNone(self.story.controls)

    def test_a_save_without_the_card_changes_nothing(self):
        self._post(off=('webstory_shown',))
        save_from_form(self.product, QueryDict('name=x'))
        self.assertFalse(self.story.is_published)

    def test_hidden_before_it_was_ever_built(self):
        draft = Product.objects.create(name='D', slug='d', sku='D', status='draft', price=5)
        save_from_form(draft, QueryDict('webstory_submitted=1&webstory_in_search=on'))
        self.assertFalse(WebStory.objects.get(product=draft).is_published)

    def test_the_editor_shows_the_cards(self):
        staff = get_user_model().objects.create_superuser(
            username='s', email='s@example.test', password='x'
        )
        self.client.force_login(staff)
        body = self.client.get(f'/dashboard/products/{self.product.pk}/').content.decode()
        self.assertIn('id="webstory-card"', body)
        self.assertIn('href="/dashboard/stories/a-tale/"', body)
        self.assertIn('name="webstory_text_lead"', body)
        self.assertNotIn(
            'id="webstory-card"', self.client.get('/dashboard/products/new/').content.decode()
        )

    def test_lindas_tools(self):
        out = webstories_set_tool.handler(slug='a-tale', shown=False, hide_pages=['lead']).output
        self.assertFalse(out['shown'])
        self.assertNotIn('lead', self._kinds())
        with self.assertRaises(ToolError):
            webstories_set_tool.handler(slug='a-tale', hide_pages=['cover'])
        with self.assertRaises(ToolError):
            webstories_get_tool.handler(slug='nope')
