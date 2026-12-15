"""Who may give a role, and which one (v0.220.0).

Roles could be given only through a developer's shell. The page that gives them must
not be judged by the enforcement mode: in "log only" every check passes, so any staff
member could have made themselves admin before roles were ever switched on.
"""

from __future__ import annotations

from core.audit.models import AuditEvent
from core.models import StoreChannel
from plugins.installed.rbac.models import Role, RoleBinding
from plugins.installed.rbac.services import can_manage, grant, has_capability, may_give

from .base import RolesCase, set_mode

PEOPLE = '/dashboard/team/people/'


class GrantTests(RolesCase):
    def _grant(self, who, user, role, **extra):
        self.client.force_login(who)
        return self.client.post(f'{PEOPLE}{user.pk}/grant/', {'role': role, **extra})

    def _revoke(self, who, binding):
        self.client.force_login(who)
        return self.client.post(f'/dashboard/team/bindings/{binding.pk}/revoke/')

    def test_the_owner_gives_and_takes_a_role(self):
        self.assertEqual(self._grant(self.owner, self.staff, 'support_agent').status_code, 302)
        binding = RoleBinding.objects.get(user=self.staff)
        self.assertEqual(binding.granted_by, self.owner)
        self.assertTrue(has_capability(self.staff, 'orders.refund'))
        self._revoke(self.owner, binding)
        self.assertFalse(has_capability(self.staff, 'orders.refund'))
        kinds = set(AuditEvent.objects.values_list('event_type', flat=True))
        self.assertLessEqual({'rbac.role_granted', 'rbac.role_revoked'}, kinds)

    def test_an_admin_gives_a_role(self):
        self._grant(self.manager, self.staff, 'analyst')
        self.assertTrue(has_capability(self.staff, 'analytics.read'))

    def test_staff_without_the_permission_are_refused_in_every_mode(self):
        for mode in ('off', 'log', 'enforce'):
            set_mode(mode)
            response = self._grant(self.staff, self.staff, 'admin')
            self.assertEqual(response.status_code, 403, mode)
        self.assertFalse(RoleBinding.objects.filter(user=self.staff).exists())

    def test_nobody_gives_more_than_they_hold(self):
        Role.objects.create(slug='team', name='Team', capabilities=['team.manage', 'crm.read'])
        lead = self.person('lead')
        grant(lead, 'team')
        self.assertTrue(can_manage(lead))
        self._grant(lead, lead, 'admin')
        self._grant(lead, self.staff, 'support_agent')
        self.assertEqual(RoleBinding.objects.filter(user__in=[lead, self.staff]).count(), 1)
        self._revoke(lead, RoleBinding.objects.get(user=self.manager))
        self.assertTrue(RoleBinding.objects.filter(user=self.manager).exists())

    def test_a_role_on_one_channel_does_not_manage_the_team(self):
        channel = StoreChannel.objects.create(slug='b', name='B', domain='b.test')
        grant(self.staff, 'admin', channel=channel)
        self.assertFalse(can_manage(self.staff))
        self.assertFalse(may_give(self.staff, Role.objects.get(slug='analyst')))

    def test_a_role_can_be_given_for_one_channel(self):
        channel = StoreChannel.objects.create(slug='b', name='B', domain='b.test')
        other = StoreChannel.objects.create(slug='c', name='C', domain='c.test')
        self._grant(self.owner, self.staff, 'analyst', channel=str(channel.pk))
        self.assertTrue(has_capability(self.staff, 'orders.read', channel=channel))
        self.assertFalse(has_capability(self.staff, 'orders.read', channel=other))

    def test_a_channel_that_is_not_there_gives_nothing(self):
        # Never "everywhere" instead of the one channel that was asked for.
        self._grant(self.owner, self.staff, 'analyst', channel='nope')
        self.assertFalse(RoleBinding.objects.filter(user=self.staff).exists())

    def test_a_customer_gets_no_role(self):
        shopper = self.person('shopper', is_staff=False)
        self.assertEqual(self._grant(self.owner, shopper, 'analyst').status_code, 404)

    def test_a_visitor_is_sent_to_sign_in(self):
        response = self.client.post(f'{PEOPLE}{self.staff.pk}/grant/', {'role': 'admin'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(RoleBinding.objects.filter(user=self.staff).exists())

    def test_a_get_changes_nothing(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(f'{PEOPLE}{self.staff.pk}/grant/').status_code, 405)

    def test_the_page_offers_controls_only_to_who_may_use_them(self):
        self.client.force_login(self.owner)
        page = self.client.get('/dashboard/apps/rbac/roles/')
        self.assertContains(page, f'{PEOPLE}{self.staff.pk}/grant/')
        self.client.force_login(self.staff)
        page = self.client.get('/dashboard/apps/rbac/roles/')
        self.assertContains(page, 'staff@x.test')
        self.assertNotContains(page, '/grant/')

    def test_managing_the_team_opens_the_page_once_roles_are_enforced(self):
        # Giving roles needs `team.manage`, not the right to change app settings.
        Role.objects.create(slug='hr', name='HR', capabilities=['team.manage', 'orders.read'])
        hr, seller = self.person('hr'), self.person('seller')
        grant(hr, 'hr')
        grant(seller, 'analyst')
        set_mode('enforce')
        self.client.force_login(hr)
        self.assertContains(self.client.get('/dashboard/apps/rbac/roles/'), 'seller@x.test')
        self.client.force_login(seller)
        self.assertEqual(self.client.get('/dashboard/apps/rbac/roles/').status_code, 403)


class RoleEditorTests(RolesCase):
    def test_a_role_is_summed_up_in_words(self):
        self.client.force_login(self.owner)
        page = self.client.get('/dashboard/apps/rbac/roles/')
        self.assertContains(page, 'Change customers, orders. Refund orders.')
        self.assertContains(page, 'See analytics, catalog, customers, orders.')

    def _save(self, who, *capabilities, pk='new', name='Packer'):
        self.client.force_login(who)
        return self.client.post(
            f'/dashboard/team/roles/{pk}/', {'name': name, 'capabilities': list(capabilities)}
        )

    def test_a_role_of_your_own(self):
        self.assertEqual(self._save(self.owner, 'orders.read', 'inventory.write').status_code, 302)
        role = Role.objects.get(slug='packer')
        # Changing something takes seeing it: its pages are gated on `.read`.
        self.assertEqual(role.capabilities, ['inventory.read', 'inventory.write', 'orders.read'])
        self.assertFalse(role.is_system)
        self._save(self.owner, 'orders.read', pk=role.pk, name='Packing')
        role.refresh_from_db()
        self.assertEqual((role.name, role.slug), ('Packing', 'packer'))
        self.assertEqual(role.capabilities, ['orders.read'])

    def test_two_roles_may_share_a_name(self):
        self._save(self.owner, 'orders.read')
        self._save(self.owner, 'crm.read')
        self.assertEqual(Role.objects.filter(name='Packer').count(), 2)

    def test_a_made_up_permission_is_refused(self):
        self.assertEqual(self._save(self.owner, 'everything.write').status_code, 200)
        self.assertFalse(Role.objects.filter(slug='packer').exists())

    def test_a_built_in_role_is_not_edited_or_deleted(self):
        role = Role.objects.get(slug='analyst')
        before = list(role.capabilities)
        self.assertEqual(self._save(self.owner, 'system.write', pk=role.pk).status_code, 403)
        self.client.post(f'/dashboard/team/roles/{role.pk}/delete/')
        role.refresh_from_db()
        self.assertEqual(role.capabilities, before)

    def test_nobody_writes_a_role_stronger_than_their_own(self):
        Role.objects.create(slug='team', name='Team', capabilities=['team.manage', 'crm.read'])
        lead = self.person('lead')
        grant(lead, 'team')
        self._save(lead, 'crm.read', 'system.write')
        self.assertFalse(Role.objects.filter(slug='packer').exists())
        strong = Role.objects.create(slug='s', name='S', capabilities=['system.write'])
        self.assertEqual(self._save(lead, 'crm.read', pk=strong.pk).status_code, 403)

    def test_a_role_somebody_holds_is_not_deleted(self):
        role = Role.objects.create(slug='packer', name='Packer', capabilities=['orders.read'])
        grant(self.staff, 'packer')
        self.client.force_login(self.owner)
        self.client.post(f'/dashboard/team/roles/{role.pk}/delete/')
        self.assertTrue(Role.objects.filter(pk=role.pk).exists())
        RoleBinding.objects.filter(role=role).delete()
        self.client.post(f'/dashboard/team/roles/{role.pk}/delete/')
        self.assertFalse(Role.objects.filter(pk=role.pk).exists())

    def test_staff_without_the_permission_are_refused(self):
        self.assertEqual(self._save(self.staff, 'orders.read').status_code, 403)

    def test_a_built_in_role_gets_what_a_release_added(self):
        # get_or_create never touched a row that was there, so a store made before a
        # capability existed kept an admin without it.
        Role.objects.filter(slug='admin').update(capabilities=['catalog.read', 'own.extra'])
        Role.ensure_system_roles()
        capabilities = Role.objects.get(slug='admin').capabilities
        self.assertIn('team.manage', capabilities)
        self.assertIn('own.extra', capabilities)
