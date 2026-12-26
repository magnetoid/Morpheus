"""Roles can be switched on: every dashboard screen names what it takes, and the
home page, the menu and the search show a person what their role allows (v0.241.0).

Until then every built-in role but admin was refused the home page, while orders,
contacts, content pages and custom fields asked for nothing at all.
"""

from __future__ import annotations

from django.urls import get_resolver

from plugins.installed.admin_dashboard.urls import _resolve_view
from plugins.installed.rbac.services import grant
from plugins.installed.rbac.tests.base import RolesCase, set_mode
from plugins.registry import app_registry

# Screens that ask for no permission, each with the reason.
OPEN = {
    # The person's own things.
    'core.assistant.views.assistant_page': 'their own chat; her tools are narrowed to their role',
    'core.assistant.views.assistant_stream': 'their own chat',
    'core.assistant.views.assistant_history': 'their own chat',
    'core.assistant.views.assistant_page_help': 'help text',
    'core.assistant.chats.chats_page': 'their own chats',
    'core.assistant.chats.chat_action': 'their own chats',
    'admin_dashboard.views_split.account.my_account': 'their own account',
    'notifications_center.views.notifications_list': 'their own notifications',
    'notifications_center.views.preferences': 'their own notifications',
    'notifications_center.views.mark_read': 'their own notifications',
    'notifications_center.views.mark_all_read': 'their own notifications',
    'notifications_center.views.act': 'their own notifications',
    'notifications_center.views.api_latest': 'their own notifications',
    'staff_mfa.views.enroll': 'their own second factor',
    'feedback.views.submit': 'anyone on the team may report a problem',
    'release_notes.help_views.help_index': 'help',
    'release_notes.help_views.help_app': 'help',
    'release_notes.help_views.help_redirect': 'help',
    # They decide for themselves what each person sees.
    'admin_dashboard.views_split.home.dashboard_home': 'each tile names its permission',
    'admin_dashboard.views_split.palette.palette_search': 'each hit names its permission',
    'core.assistant.views_proposals.proposals_page': 'lists what the person may approve',
    'core.assistant.views_proposals.ops_proposal_action': 'asks for each app it changes',
    'metafields.views.api_list': 'asks for the record the field is on',
    'metafields.views.api_set': 'asks for the record the field is on',
    'metafields.views.api_delete': 'asks for the record the field is on',
    'metafields.views.panel_save': 'asks for the record the field is on',
    'seo.views.seo_site_audit_run': 'asks inside, on POST',
    'admin_dashboard.urls.plugin_page_router': "asks for the page's own permission",
    'admin_dashboard.urls.plugin_settings_redirect': 'a redirect',
    # Who may manage the team never depends on the enforcement mode.
    'rbac.dashboard.roles_page': 'rbac.services.can_manage',
    'rbac.dashboard.role_grant': 'rbac.services.can_manage',
    'rbac.dashboard.role_revoke': 'rbac.services.can_manage',
    'rbac.dashboard.role_edit': 'rbac.services.can_manage',
    'rbac.dashboard.role_delete': 'rbac.services.can_manage',
    'rbac.dashboard.enforcement_set': 'rbac.services.can_manage',
    'release_notes.restore_views.restore_backup': 'superusers only',
    'bookvault.views.webhook_product_link': 'a signed webhook, no person',
}


def _routes(patterns, prefix=''):
    for p in patterns:
        route = prefix + str(p.pattern)
        if hasattr(p, 'url_patterns'):
            yield from _routes(p.url_patterns, route)
        else:
            yield route, p.callback


def _name(view) -> str:
    return f'{view.__module__}.{view.__name__}'.replace('plugins.installed.', '')


class EveryScreenTests(RolesCase):
    def test_every_dashboard_screen_names_its_permission(self):
        views = {
            _name(v): v
            for route, v in _routes(get_resolver().url_patterns)
            if route.startswith('dashboard/')
        }
        pages = [_resolve_view(p.view) for p in app_registry.dashboard_pages()]
        views.update({_name(v): v for v in pages if v})
        self.assertGreater(len(views), 200)
        bare = sorted(
            n
            for n, v in views.items()
            if not getattr(v, 'required_capability', '') and n not in OPEN
        )
        self.assertEqual(bare, [], 'add @require_capability, or a reason in OPEN')


class HomeTests(RolesCase):
    HOME = '/dashboard/'

    def _as(self, role):
        person = self.person(role)
        grant(person, role)
        self.client.force_login(person)
        return person

    def _order(self):
        from djmoney.money import Money

        from plugins.installed.orders.models import Order

        return Order.objects.create(
            email='shopper-on-home@x.test', subtotal=Money(10, 'USD'), total=Money(10, 'USD')
        )

    def test_every_built_in_role_opens_the_home_page(self):
        from plugins.installed.rbac.models import _DEFAULT_TEMPLATES

        set_mode('enforce')
        for role in _DEFAULT_TEMPLATES:
            with self.subTest(role=role):
                self._as(role)
                self.assertEqual(self.client.get(self.HOME).status_code, 200)

    def test_support_sees_orders_and_not_the_system(self):
        self._order()
        set_mode('enforce')
        self._as('support_agent')
        page = self.client.get(self.HOME)
        self.assertContains(page, 'shopper-on-home@x.test')
        self.assertNotContains(page, 'Set up your store')
        self.assertNotContains(page, 'every agent route through')

    def test_a_content_editor_sees_no_order_and_no_sales(self):
        self._order()
        set_mode('enforce')
        self._as('content_editor')
        page = self.client.get(self.HOME)
        self.assertNotContains(page, 'shopper-on-home@x.test')
        self.assertNotContains(page, 'Total sales')
        self.assertNotContains(page, 'Recent orders')

    def test_a_tile_that_names_no_permission_is_for_whoever_reads_the_system(self):
        from morpheus.core import MorpheusEvents, hook_registry

        def tile(value, **kw):
            return [*value, {'label': 'Out-of-tree tile', 'value': 1, 'icon': 'x'}]

        before = list(hook_registry._handlers.get(MorpheusEvents.DASHBOARD_KPIS, []))
        self.addCleanup(hook_registry._handlers.__setitem__, MorpheusEvents.DASHBOARD_KPIS, before)
        hook_registry.register(MorpheusEvents.DASHBOARD_KPIS, tile, priority=99)
        set_mode('enforce')
        self._as('support_agent')
        self.assertNotContains(self.client.get(self.HOME), 'Out-of-tree tile')
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(self.HOME), 'Out-of-tree tile')

    def test_nothing_is_hidden_while_roles_only_log(self):
        self._order()
        self.client.force_login(self.staff)
        page = self.client.get(self.HOME)
        self.assertContains(page, 'shopper-on-home@x.test')
        self.assertContains(page, 'Total sales')


class ScreensTests(RolesCase):
    SCREENS = {
        '/dashboard/orders/': 'support_agent',
        '/dashboard/customers/': 'support_agent',
        '/dashboard/products/': 'inventory_manager',
        '/dashboard/collections/': 'inventory_manager',
        '/dashboard/apps/cms/pages/': 'content_editor',
        '/dashboard/cms/pages/new/': 'content_editor',
        '/dashboard/cms/menus/new/': 'content_editor',
        '/dashboard/metafields/': 'admin',
        '/dashboard/subscriptions/': 'support_agent',
        '/dashboard/errors/': 'admin',
    }

    def test_open_to_the_role_and_shut_to_staff_without_one(self):
        set_mode('enforce')
        for url, role in self.SCREENS.items():
            with self.subTest(url=url):
                holder = self.person(f'{role}{abs(hash(url))}')
                grant(holder, role)
                self.client.force_login(holder)
                self.assertEqual(self.client.get(url).status_code, 200)
                self.client.force_login(self.staff)
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_a_plan_is_changed_only_by_who_runs_payments(self):
        from plugins.installed.subscriptions.models import Plan

        set_mode('enforce')
        support = self.person('support')
        grant(support, 'support_agent')
        self.client.force_login(support)
        post = {'action': 'create_plan', 'name': 'Gold', 'price': '5'}
        self.assertEqual(self.client.post('/dashboard/subscriptions/', post).status_code, 403)
        self.assertFalse(Plan.objects.filter(name='Gold').exists())
        self.client.force_login(self.manager)
        self.client.post('/dashboard/subscriptions/', post)
        self.assertTrue(Plan.objects.filter(name='Gold').exists())

    def test_a_custom_field_takes_the_permission_of_its_record(self):
        from plugins.installed.catalog.models import Product
        from plugins.installed.metafields.models import Metafield

        product = Product.objects.create(name='P', slug='p-field', price=1)
        person = self.person('field-of-a-contact')
        post = {'key': 'k', 'value': 'v'}
        set_mode('enforce')
        support = self.person('support')
        grant(support, 'support_agent')
        self.client.force_login(support)
        url = '/dashboard/metafields/api/set/'
        on_product = {**post, 'model': 'catalog.product', 'object_id': str(product.pk)}
        on_person = {**post, 'model': 'customers.customer', 'object_id': str(person.pk)}
        self.assertEqual(self.client.post(url, on_product).status_code, 403)
        self.assertEqual(self.client.post(url, on_person).status_code, 200)
        self.assertEqual(Metafield.objects.count(), 1)

    def test_a_refusal_is_a_page_that_leads_back(self):
        set_mode('enforce')
        self.client.force_login(self.staff)
        page = self.client.get('/dashboard/orders/')
        self.assertContains(page, 'href="/dashboard/"', status_code=403)
        self.assertContains(page, 'orders.read', status_code=403)


class MenuTests(RolesCase):
    def _nav(self, user):
        from django.test import RequestFactory

        from plugins.installed.admin_dashboard import navigation

        request = RequestFactory().get('/dashboard/')
        request.user = user
        nav = navigation.build(request)
        return {s['key'] for s in nav['sections']}, nav

    def test_the_menu_lists_what_the_role_opens(self):
        set_mode('enforce')
        support = self.person('support')
        grant(support, 'support_agent')
        keys, nav = self._nav(support)
        self.assertIn('orders', keys)
        self.assertIn('customers', keys)
        # A travel store lists its stays under Products, and those are support's.
        listed = {s['url'] for s in nav['sections']}
        self.assertNotIn('/dashboard/products/', listed)
        self.assertNotIn('marketing', keys)
        self.assertFalse(nav['settings'])
        self.assertEqual(nav['categories'], [])

    def test_the_menu_is_whole_for_an_admin_and_while_roles_only_log(self):
        logged, _ = self._nav(self.staff)
        set_mode('enforce')
        admin, nav = self._nav(self.manager)
        self.assertEqual(admin, logged)
        self.assertTrue(nav['settings'])

    def test_the_search_answers_with_what_the_role_opens(self):
        set_mode('enforce')
        support = self.person('support')
        grant(support, 'support_agent')
        self.client.force_login(support)
        hits = self.client.get('/dashboard/palette/search/', {'q': 'orders'}).json()['hits']
        self.assertIn('/dashboard/orders/', {h['url'] for h in hits})
        urls = {
            h['url']
            for q in ('products', 'settings', 'payments', 'roles')
            for h in self.client.get('/dashboard/palette/search/', {'q': q}).json()['hits']
        }
        self.assertNotIn('/dashboard/products/', urls)
        self.assertFalse([u for u in urls if u.startswith('/dashboard/settings/')], urls)
        self.assertFalse([u for u in urls if '/apps/rbac/' in u], urls)

    def test_a_card_opens_for_whoever_is_shown_it(self):
        from plugins.installed.admin_dashboard.navigation import url_capability

        shut = {
            card.title: (card.capability, needs)
            for card in app_registry.dashboard_cards()
            if card.url and (needs := url_capability(card.url)) not in ('', card.capability)
        }
        self.assertEqual(shut, {}, 'the card and its page ask for different permissions')
