from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from plugins.installed.rbac.models import Role
from plugins.installed.rbac.services import grant
from plugins.registry import app_registry


def set_mode(mode: str) -> None:
    plugin = app_registry.get('rbac')
    plugin.set_config('enforcement_mode', mode)
    plugin.invalidate_config_cache()


class RolesCase(TestCase):
    def setUp(self):
        cache.clear()
        Role.ensure_system_roles()
        self.addCleanup(app_registry.get('rbac').invalidate_config_cache)
        self.owner = self.person('owner', is_superuser=True)
        self.manager = self.person('manager')
        grant(self.manager, 'admin', granted_by=self.owner)
        self.staff = self.person('staff')

    def person(self, name, **kw):
        kw.setdefault('is_staff', True)
        return get_user_model().objects.create_user(
            username=name, email=f'{name}@x.test', password='pw-for-tests', **kw
        )
