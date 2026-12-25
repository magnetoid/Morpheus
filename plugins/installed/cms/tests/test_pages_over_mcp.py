"""A store token writes pages over MCP (v0.239.2): the tools existed for Linda
but were not offered to a token, so a content system could list pages and
publish them and never write one."""

from __future__ import annotations

import json
import uuid

from django.core.cache import cache
from django.test import Client, TestCase

from plugins.installed.cms.models import Page

TOKEN = 'mph_' + 'pages-over-mcp-test-' + '0123456789abcdef'


class PagesOverMcpTests(TestCase):
    def _token(self, *, approved):
        from plugins.models import PluginConfig

        cache.clear()
        PluginConfig.objects.update_or_create(
            plugin_name='agent_mcp',
            defaults={
                'config': {
                    'public_keys': [
                        {
                            'id': str(uuid.uuid4()),
                            'label': 'content',
                            'token': TOKEN,
                            'mcp_scopes': ['cms.read', 'cms.write'],
                            'approved_tools': approved,
                        }
                    ]
                }
            },
        )

    def _rpc(self, method, params=None):
        body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}})
        return (
            Client()
            .post(
                '/mcp/admin/v1/',
                data=body,
                content_type='application/json',
                HTTP_AUTHORIZATION=f'Bearer {TOKEN}',
            )
            .json()
        )

    def _call(self, name, arguments):
        answer = self._rpc('tools/call', {'name': name, 'arguments': arguments})
        return answer.get('result') or {'isError': True, **answer}

    def test_a_token_writes_reads_and_changes_a_page(self):
        self._token(approved=['cms.create_page', 'cms.update_page'])
        listed = {t['name'] for t in self._rpc('tools/list')['result']['tools']}
        for name in ('cms.get_page', 'cms.create_page', 'cms.update_page'):
            self.assertIn(name, listed)
        made = self._call(
            'cms.create_page',
            {'title': 'Before it arrives', 'body': '<p>Check the doors.</p>', 'state': 'published'},
        )
        self.assertFalse(made.get('isError'), made)
        page = Page.objects.get(slug='before-it-arrives')
        self.assertEqual(page.state, 'published')
        self.assertFalse(self._call('cms.get_page', {'slug': page.slug}).get('isError'))
        changed = self._call('cms.update_page', {'slug': page.slug, 'title': 'Planning the room'})
        self.assertFalse(changed.get('isError'), changed)
        page.refresh_from_db()
        self.assertEqual(page.title, 'Planning the room')

    def test_a_token_without_the_grant_writes_nothing(self):
        self._token(approved=[])
        self._call('cms.create_page', {'title': 'Not allowed', 'body': '<p>x</p>'})
        self.assertFalse(Page.objects.filter(slug='not-allowed').exists())

    def test_a_token_without_the_scope_is_not_offered_the_tools(self):
        from plugins.models import PluginConfig

        self._token(approved=['cms.create_page'])
        row = PluginConfig.objects.get(plugin_name='agent_mcp')
        row.config['public_keys'][0]['mcp_scopes'] = ['i18n.read']
        row.save()
        cache.clear()
        self._call('cms.create_page', {'title': 'No scope', 'body': '<p>x</p>'})
        self.assertFalse(Page.objects.filter(slug='no-scope').exists())

    def test_a_token_is_offered_the_menu_tools(self):
        self._token(approved=['cms.save_menu', 'cms.save_menu_item'])
        listed = {t['name'] for t in self._rpc('tools/list')['result']['tools']}
        for name in ('cms.menus', 'cms.save_menu', 'cms.save_menu_item', 'cms.remove_menu_item'):
            self.assertIn(name, listed)
        made = self._call('cms.save_menu', {'key': 'footer', 'label': 'Guides'})
        self.assertFalse(made.get('isError'), made)
        added = self._call(
            'cms.save_menu_item',
            {'menu': 'footer', 'label': 'Buying questions', 'url': '/p/buying-questions/'},
        )
        self.assertFalse(added.get('isError'), added)
        from plugins.installed.cms.services import get_menu

        self.assertEqual([i['url'] for i in get_menu('footer')['items']], ['/p/buying-questions/'])
