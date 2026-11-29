"""Linda reads and sets the store's brand images (v0.202.0, ADR 0039).

A person uploads a file; Linda cannot. She can make an image that is already in
the store's media (the media library) the logo, the symbol or the browser icon,
after the merchant's yes, and it is checked by the rule the upload form uses.
"""

from __future__ import annotations

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.test import TestCase

from core.agents.tools import ToolError
from core.assistant.tools import admin_ops
from core.tests.test_brand import SVG, png, store


class BrandToolsTests(TestCase):
    def setUp(self):
        self.path = default_storage.save('library/bb/mark.png', ContentFile(png()))
        self.addCleanup(default_storage.delete, self.path)

    def _tool(self, name):
        tool = {
            'store.brand': admin_ops.store_brand_tool,
            'store.set_brand_image': admin_ops.store_set_brand_image_tool,
        }[name]
        self.assertEqual(tool.name, name)
        return tool

    def test_reading_is_open_and_setting_waits_for_the_merchants_yes(self):
        read, write = self._tool('store.brand'), self._tool('store.set_brand_image')
        self.assertFalse(read.requires_approval)
        self.assertEqual(read.scopes, ['system.read'])
        self.assertTrue(write.requires_approval)
        self.assertEqual(write.scopes, ['system.write'])
        with self.assertRaises(ToolError):
            write.invoke({'kind': 'logo', 'source': f'/media/{self.path}'})

    def test_she_says_what_is_set_and_where_it_shows(self):
        store(logo=('logo.svg', SVG))
        output = self._tool('store.brand').invoke({}).output
        by_kind = {image['kind']: image for image in output['images']}
        self.assertEqual(set(by_kind), {'logo', 'symbol', 'favicon'})
        self.assertTrue(by_kind['logo']['url'].endswith('.svg'))
        self.assertEqual(by_kind['symbol']['url'], '')
        self.assertIn('header', by_kind['logo']['shows'])

    def test_the_tab_icon_is_not_reported_as_set_while_the_symbol_stands_in(self):
        store(symbol=('mark.png', png()))
        output = self._tool('store.brand').invoke({}).output
        by_kind = {image['kind']: image for image in output['images']}
        self.assertEqual(by_kind['favicon']['url'], '')
        self.assertTrue(by_kind['symbol']['url'])

    def test_she_sets_an_image_from_the_stores_media_and_takes_it_off(self):
        write = self._tool('store.set_brand_image')
        result = write.invoke(
            {'kind': 'symbol', 'source': f'/media/{self.path}', 'confirmed': True}
        )
        self.assertIn('/store/', result.output['url'])
        self.assertEqual(store().symbol.url, result.output['url'])

        removed = write.invoke({'kind': 'symbol', 'remove': True, 'confirmed': True})
        self.assertIs(removed.output['removed'], True)
        self.assertFalse(store().symbol)

    def test_a_refusal_reaches_her_as_the_reason_and_changes_nothing(self):
        write = self._tool('store.set_brand_image')
        for arguments, said in (
            ({'kind': 'logo', 'source': '/media/digital/book.pdf'}, "store's media"),
            ({'kind': 'logo', 'source': 'https://example.com/logo.png'}, 'no such file'),
            ({'kind': 'logo'}, 'Pass `source`'),
        ):
            with self.subTest(arguments=arguments), self.assertRaises(ToolError) as refused:
                write.invoke({**arguments, 'confirmed': True})
            self.assertIn(said, str(refused.exception))
            self.assertIn('Nothing was changed', str(refused.exception))
        self.assertFalse(store().logo)
