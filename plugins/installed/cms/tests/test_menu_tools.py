"""Linda changes menus, and a page's publishing fields (v0.212.0)."""

from __future__ import annotations

from django.test import TestCase

from morpheus.core import ToolError
from plugins.installed.cms import agent_tools as pages
from plugins.installed.cms import menu_tools as t
from plugins.installed.cms.models import Menu, Page


class MenuToolTests(TestCase):
    def setUp(self):
        t.save_menu_tool.handler(key='zmenu', label='Z')
        for label in ('One', 'Two'):
            out = t.save_menu_item_tool.handler(menu='zmenu', label=label, url=f'/{label}/').output
        self.ids = [i['id'] for i in out['items']]

    def labels(self):
        return list(
            Menu.objects.get(key='zmenu').items.order_by('order').values_list('label', flat=True)
        )

    def test_add_move_and_remove(self):
        t.save_menu_item_tool.handler(menu='zmenu', label='Zero', url='/z/', position=1)
        self.assertEqual(self.labels(), ['Zero', 'One', 'Two'])
        t.save_menu_item_tool.handler(menu='zmenu', item_id=self.ids[1], position=2)
        self.assertEqual(self.labels(), ['Zero', 'Two', 'One'])
        t.remove_menu_item_tool.handler(menu='zmenu', item_id=self.ids[0])
        self.assertEqual(self.labels(), ['Zero', 'Two'])

    def test_a_script_is_no_link(self):
        for bad in ('javascript:alert(1)', ' JavaScript:alert(1)', 'data:text/html,x', 'journal'):
            with self.assertRaises(ToolError, msg=bad):
                t.save_menu_item_tool.handler(menu='zmenu', item_id=self.ids[0], url=bad)

    def test_rename_and_delete(self):
        Menu.objects.create(key='taken', label='T')
        with self.assertRaises(ToolError):
            t.save_menu_tool.handler(key='zmenu', new_key='taken')
        t.save_menu_tool.handler(key='zmenu', new_key='zother', is_active=False)
        t.delete_menu_tool.handler(key='zother')
        self.assertFalse(Menu.objects.filter(key__in=('zmenu', 'zother')).exists())


class PageFieldTests(TestCase):
    def test_journal_fields(self):
        pages.create_page_tool.handler(
            title='Zephyr', body='x', is_journal=True, author='Ann', sources=['A', ' ']
        )
        page = Page.objects.get(slug='zephyr')
        self.assertEqual(
            page.metadata, {'category': 'journal', 'author': 'Ann', 'citations': ['A']}
        )
        pages.update_page_tool.handler(
            slug='zephyr', is_journal=False, publish_at='2030-01-02T10:00', new_slug='zephyrs'
        )
        page.refresh_from_db()
        self.assertEqual((page.slug, page.metadata.get('category')), ('zephyrs', None))
        self.assertEqual(page.publish_at.year, 2030)
        pages.update_page_tool.handler(slug='zephyrs', publish_at='')
        page.refresh_from_db()
        self.assertIsNone(page.publish_at)

    def test_refused(self):
        pages.create_page_tool.handler(title='Zephyr', body='x')
        with self.assertRaises(ToolError):
            pages.create_page_tool.handler(title='Zephyr', body='x')
        for bad in (
            {'publish_at': 'soon'},
            {'publish_at': '2030-13-40T10:00'},
            {'cover_image': 'javascript:1'},
            {'new_slug': '!!'},
        ):
            with self.assertRaises(ToolError, msg=bad):
                pages.update_page_tool.handler(slug='zephyr', **bad)

    def test_duplicate(self):
        pages.create_page_tool.handler(title='Zephyr', body='x', state='published')
        out = pages.duplicate_page_tool.handler(slug='zephyr').output
        self.assertEqual(out, {'slug': 'zephyr-copy', 'state': 'draft'})
