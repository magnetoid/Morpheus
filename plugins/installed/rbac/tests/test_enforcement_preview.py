"""What switching roles on would deny, before it does (v0.220.0)."""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from core import authz
from core.audit.models import AuditEvent
from plugins.installed.rbac.report import staff_without_role, would_deny
from plugins.installed.rbac.services import grant

from .base import RolesCase, set_mode


class ReportTests(RolesCase):
    def test_one_row_a_day_for_each_person_and_permission(self):
        for _ in range(5):
            authz.check(self.staff, 'orders.refund', target='/dashboard/orders/1/refund/')
        authz.check(self.staff, 'catalog.write')
        events = AuditEvent.objects.filter(event_type='authz.would_deny')
        self.assertEqual(events.count(), 2)

    def test_a_real_denial_is_always_recorded(self):
        set_mode('enforce')
        for _ in range(3):
            authz.check(self.staff, 'orders.refund')
        self.assertEqual(AuditEvent.objects.filter(event_type='authz.denied').count(), 3)

    def test_it_lists_who_would_lose_what(self):
        authz.check(self.staff, 'orders.refund', target='/dashboard/orders/1/refund/')
        (person,) = would_deny()
        self.assertEqual(person['user'], self.staff)
        self.assertEqual([c['capability'] for c in person['capabilities']], ['orders.refund'])
        self.assertEqual(person['capabilities'][0]['target'], '/dashboard/orders/1/refund/')

    def test_a_role_given_since_clears_it(self):
        authz.check(self.staff, 'orders.refund')
        grant(self.staff, 'support_agent')
        self.assertEqual(would_deny(), [])

    def test_old_attempts_and_people_who_left_are_not_listed(self):
        authz.check(self.staff, 'orders.refund')
        AuditEvent.objects.update(created_at=timezone.now() - timedelta(days=8))
        self.assertEqual(would_deny(), [])
        AuditEvent.objects.update(created_at=timezone.now())
        self.staff.is_active = False
        self.staff.save()
        self.assertEqual(would_deny(), [])

    def test_staff_without_a_role(self):
        self.assertEqual(list(staff_without_role()), [self.staff])


class SwitchTests(RolesCase):
    URL = '/dashboard/team/enforcement/'
    SETTINGS = '/dashboard/settings/rbac/'

    def _mode(self):
        return authz.enforcement_mode()

    def _switch(self, who, **data):
        self.client.force_login(who)
        return self.client.post(self.URL, data)

    def test_it_is_refused_while_someone_has_no_role(self):
        self._switch(self.owner, mode='enforce')
        self.assertEqual(self._mode(), 'log')

    def test_the_owner_may_accept_that(self):
        self._switch(self.owner, mode='enforce', accept='on')
        self.assertEqual(self._mode(), 'enforce')

    def test_it_is_plain_once_everyone_has_one(self):
        grant(self.staff, 'analyst')
        self._switch(self.manager, mode='enforce')
        self.assertEqual(self._mode(), 'enforce')

    def test_staff_cannot_switch_it_off(self):
        set_mode('enforce')
        self.assertEqual(self._switch(self.staff, mode='off').status_code, 403)
        self.assertEqual(self._mode(), 'enforce')

    def _settings(self, who, mode, **headers):
        self.client.force_login(who)
        return self.client.post(self.SETTINGS, {'enforcement_mode': mode}, **headers)

    def test_the_settings_form_obeys_the_same_rule(self):
        # It saved for any staff member, so roles could be switched off by whoever
        # they were meant to limit.
        for mode in ('log', 'enforce'):
            set_mode(mode)
            self._settings(self.staff, 'off')
            self.assertEqual(self._mode(), mode)
        set_mode('log')
        response = self._settings(self.owner, 'enforce', HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['ok'])
        self.assertIn('staff@x.test', response.json()['error'])
        self.assertEqual(self._mode(), 'log')

    def test_saving_the_form_unchanged_is_fine(self):
        self.assertIn(self._settings(self.owner, 'log').status_code, (200, 302))

    def test_enforced_roles_guard_every_apps_settings(self):
        from plugins.registry import app_registry

        set_mode('enforce')
        grant(self.staff, 'analyst')
        self.client.force_login(self.staff)
        response = self.client.post(
            '/dashboard/settings/returns_portal/', {'return_window_days': '3'}
        )
        self.assertEqual(response.status_code, 403)
        app = app_registry.get('returns_portal')
        app.invalidate_config_cache()
        self.assertNotEqual(app.get_config_value('return_window_days', 30), 3)
