"""A product's 3D model: what is accepted, where it is kept, and who may change it."""

from __future__ import annotations

import base64
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from djmoney.money import Money

from morpheus.core import MorpheusEvents, ToolError, hook_registry
from plugins.installed.catalog.models import Product
from plugins.installed.media_3d import glb
from plugins.installed.media_3d.agent_tools import (
    products_3d_models_tool,
    products_set_3d_model_tool,
)
from plugins.installed.media_3d.models import Asset3D
from plugins.installed.media_3d.tests import make_glb
from plugins.registry import app_registry
from plugins.testing import set_app_settings


def product(slug='chamber', **fields) -> Product:
    return Product.objects.create(
        name=slug.title(), slug=slug, sku=slug.upper(), price=Money(10, 'USD'), **fields
    )


class CheckTests(TestCase):
    def refused(self, data: bytes) -> str:
        with self.assertRaises(glb.ModelError) as caught:
            glb.check(data)
        return str(caught.exception)

    def test_a_whole_file_passes(self):
        glb.check(make_glb())

    def test_a_file_that_only_has_the_name_is_refused(self):
        self.assertIn('.glb file', self.refused(b'<html>not a model</html>' * 4))
        self.assertIn('.glb file', self.refused(b''))

    def test_a_cut_off_upload_is_refused(self):
        self.assertIn('incomplete', self.refused(make_glb()[:-8]))

    def test_an_older_format_is_refused(self):
        data = bytearray(make_glb())
        data[4] = 1
        self.assertIn('glTF 2.0', self.refused(bytes(data)))

    def test_a_file_without_shapes_is_refused(self):
        self.assertIn('no shapes', self.refused(make_glb({'meshes': []})))

    def test_a_model_that_fetches_from_another_site_is_refused(self):
        away = {'images': [{'uri': 'https://elsewhere.example/skin.png'}]}
        self.assertIn('other files', self.refused(make_glb(away)))
        glb.check(make_glb({'images': [{'uri': 'data:image/png;base64,AAAA'}]}))

    def test_unreadable_contents_are_refused(self):
        data = make_glb()
        self.assertIn('could not be read', self.refused(data[:20] + b'!' + data[21:]))
        self.assertIn('could not be read', self.refused(make_glb({'images': ['x']})))


class StoreTests(TestCase):
    def test_the_file_is_named_after_the_product_and_replaced_whole(self):
        item = product()
        with self.captureOnCommitCallbacks(execute=True):
            first = glb.save(item, make_glb()).glb_file.name
        self.assertRegex(first, r'^products/3d/chamber-[0-9a-f]{6}\.glb$')
        with self.captureOnCommitCallbacks(execute=True):
            second = glb.save(item, make_glb(body=b'\1' * 36)).glb_file.name
        self.assertNotEqual(first, second)
        self.assertFalse(default_storage.exists(first))
        self.assertTrue(default_storage.exists(second))
        self.assertEqual(Asset3D.objects.get().glb_size_bytes, len(make_glb()))

    def test_the_file_goes_with_the_product(self):
        item = product()
        name = glb.save(item, make_glb()).glb_file.name
        with self.captureOnCommitCallbacks(execute=True):
            item.delete()
        self.assertFalse(default_storage.exists(name))

    def test_a_refused_file_leaves_the_model_there_was(self):
        item = product()
        name = glb.save(item, make_glb()).glb_file.name
        with self.captureOnCommitCallbacks(execute=True), self.assertRaises(glb.ModelError):
            glb.save(item, b'nonsense' * 10)
        self.assertEqual(glb.of(item).glb_file.name, name)
        self.assertTrue(default_storage.exists(name))

    def test_a_file_over_the_setting_is_refused(self):
        with mock.patch.object(glb, 'max_mb', return_value=1), self.assertRaises(glb.ModelError):
            glb.save(product(), make_glb(body=b'\0' * (1024 * 1024 + 4)))

    def test_a_copied_product_gets_a_file_of_its_own(self):
        from plugins.installed.catalog.duplicate import duplicate_product

        item = product()
        name = glb.save(item, make_glb()).glb_file.name
        copy = duplicate_product(item)
        self.assertNotEqual(glb.of(copy).glb_file.name, name)
        self.assertEqual(glb.of(copy).glb_file.read(), make_glb())


class EditorTests(TestCase):
    def setUp(self):
        self.item = product()
        self.url = f'/dashboard/products/{self.item.pk}/'
        self.client.force_login(
            get_user_model().objects.create_superuser(
                username='boss', email='boss@example.test', password='x'
            )
        )

    def post(self, **extra):
        page = self.client.get(self.url)
        form = page.context['form']
        data = {
            name: '' if (value := form[name].value()) is None else value
            for name in form.fields
            if not isinstance(form[name].value(), bool) or form[name].value()
        }
        return self.client.post(self.url, {**data, **extra}, follow=True)

    def test_the_card_stores_a_file_and_its_x_removes_it(self):
        self.assertContains(self.client.get(self.url), 'name="model_3d"')
        self.post(model_3d=SimpleUploadedFile('chamber.glb', make_glb()))
        self.assertIsNotNone(glb.of(self.item))
        self.assertContains(self.client.get(self.url), glb.of(self.item).glb_file.url)
        self.post()
        self.assertIsNotNone(glb.of(self.item), 'a save that names no file keeps the model')
        self.post(**{'model_3d-clear': 'on'})
        self.assertIsNone(glb.of(self.item))

    def test_a_wrong_file_says_why(self):
        answer = self.post(model_3d=SimpleUploadedFile('chamber.glb', b'not a model at all, no'))
        self.assertContains(answer, 'The 3D model must be a .glb file.')
        self.assertIsNone(glb.of(self.item))


def set_model(**args) -> dict:
    return products_set_3d_model_tool.invoke(args).output


class ToolTests(TestCase):
    def test_linda_adds_lists_and_removes_a_model(self):
        item = product()
        inline = base64.b64encode(make_glb()).decode()
        saved = set_model(slug=item.slug, data_base64=inline)
        self.assertTrue(saved['file'].endswith('.glb'))
        listed = products_3d_models_tool.invoke({}).output
        self.assertEqual([m['slug'] for m in listed['models']], ['chamber'])
        self.assertEqual(products_3d_models_tool.invoke({'slug': 'other'}).output['count'], 0)
        self.assertTrue(set_model(slug=item.slug, remove=True)['removed'])
        self.assertFalse(set_model(sku=item.sku, remove=True)['removed'])

    def test_what_it_cannot_do_it_says(self):
        item = product()
        for call in (
            {'slug': 'nothing', 'remove': True},
            {'id': 'no-uuid', 'remove': True},
            {'slug': item.slug},
            {'slug': item.slug, 'url': 'https://x.example/a.glb', 'remove': True},
            {'slug': item.slug, 'data_base64': 'not base64!'},
            {'slug': item.slug, 'data_base64': base64.b64encode(b'x' * 40).decode()},
            {'slug': item.slug, 'url': 'http://x.example/a.glb'},
            {'slug': item.slug, 'url': 'https://127.0.0.1/a.glb'},
        ):
            with self.subTest(call=call), self.assertRaises(ToolError):
                products_set_3d_model_tool.invoke(call)
        self.assertFalse(Asset3D.objects.exists())

    def test_the_largest_inline_model_fits_a_request(self):
        # It said 5 MB, and a request over 2.5 MB was refused before the tool ran.
        from django.conf import settings

        from plugins.installed.media_3d import agent_tools

        call = len(base64.b64encode(b'x' * int(agent_tools._MAX_INLINE_MB * 1024 * 1024))) + 2048
        self.assertLessEqual(call, settings.DATA_UPLOAD_MAX_MEMORY_SIZE)
        said = products_set_3d_model_tool.schema['properties']['data_base64']['description']
        self.assertIn(f'{agent_tools._MAX_INLINE_MB} MB', said)

    def test_a_file_by_address_stops_at_the_limit(self):
        item = product()
        answer = mock.MagicMock()
        answer.__enter__.return_value = answer
        answer.iter_content.return_value = iter([make_glb()])
        with mock.patch('core.net.outbound_request', return_value=answer) as sent:
            set_model(slug=item.slug, url='https://files.example/a.glb')
        self.assertEqual(sent.call_args.args, ('get', 'https://files.example/a.glb'))
        self.assertIsNotNone(glb.of(item))
        answer.iter_content.return_value = iter([b'\0' * 1024 * 1024] * 40)
        with (
            mock.patch('core.net.outbound_request', return_value=answer),
            self.assertRaises(ToolError),
        ):
            set_model(slug=item.slug, url='https://files.example/a.glb')

    def test_an_outside_token_reaches_both(self):
        from plugins.installed.agent_mcp.servers import ADMIN_REGISTRY_TOOLS

        self.assertLessEqual({'products.3d_models', 'products.set_3d_model'}, ADMIN_REGISTRY_TOOLS)


class CachedPageTests(TestCase):
    """A page kept at the edge names the model's file, which a new model replaces."""

    def purged(self, change) -> list[str]:
        paths = []

        def answer(urls=None, **kwargs):
            paths.extend(urls)

        hook_registry.register(MorpheusEvents.EDGE_PURGE_URLS, answer)
        self.addCleanup(hook_registry.unregister, MorpheusEvents.EDGE_PURGE_URLS, answer)
        with self.captureOnCommitCallbacks(execute=True):
            change()
            self.assertEqual(paths, [], 'only once the change is saved')
        return paths

    def test_a_new_model_drops_the_page_once(self):
        item = product()
        self.assertEqual(self.purged(lambda: glb.save(item, make_glb())), ['/products/chamber/'])

    def test_another_model_drops_it_again(self):
        item = product()
        glb.save(item, make_glb())
        self.assertEqual(self.purged(lambda: glb.save(item, make_glb())), ['/products/chamber/'])

    def test_a_removed_model_drops_it_too(self):
        item = product()
        glb.save(item, make_glb())
        self.assertEqual(self.purged(lambda: glb.remove(item)), ['/products/chamber/'])

    def test_deleting_the_product_is_not_held_up(self):
        item = product()
        glb.save(item, make_glb())
        self.assertEqual(self.purged(item.delete), ['/products/chamber/'])


class PageTests(TestCase):
    def setUp(self):
        self.item = product(status='active')

    def page(self) -> str:
        return self.client.get(f'/products/{self.item.slug}/').content.decode()

    def test_only_a_product_with_a_model_offers_the_view(self):
        self.assertNotIn('data-m3d-open', self.page())
        asset = glb.save(self.item, make_glb())
        page = self.page()
        self.assertIn('data-m3d-open', page)
        self.assertIn(f'data-model="{asset.glb_file.url}"', page)
        self.assertIn('data-room', page)

    def test_the_page_itself_loads_neither_viewer_nor_model(self):
        glb.save(self.item, make_glb())
        page = self.page()
        for tag in ('<model-viewer', 'rel="modulepreload"', 'type="module" src="/static/media_3d'):
            self.assertNotIn(tag, page)
        self.assertEqual(page.count('model-viewer'), 1, 'its address, for the script to fetch')

    def test_the_settings_reach_the_page(self):
        glb.save(self.item, make_glb())
        set_app_settings(self, 'media_3d', in_room=False, viewer_note='A simplified model <b>')
        page = self.page()
        self.assertNotIn('data-room', page)
        self.assertNotIn('data-m3d-room', page)
        self.assertIn('A simplified model &lt;b&gt;', page)

    def test_switched_off_it_leaves_the_page(self):
        glb.save(self.item, make_glb())
        app_registry.deactivate('media_3d')
        self.addCleanup(app_registry.activate, 'media_3d')
        self.assertNotIn('data-m3d-open', self.page())

    def test_a_model_is_served_as_a_model(self):
        import mimetypes

        self.assertEqual(mimetypes.guess_type('a.glb')[0], 'model/gltf-binary')
