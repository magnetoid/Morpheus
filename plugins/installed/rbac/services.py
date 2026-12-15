"""RBAC services."""

from __future__ import annotations

import logging

logger = logging.getLogger('morpheus.rbac')


def has_capability(user, capability: str, *, channel=None) -> bool:
    """True if `user` is granted `capability` (optionally on `channel`).

    - Superusers always pass.
    - Channel-bound role: matches when binding.channel == channel OR binding.channel IS NULL.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    from plugins.installed.rbac.models import RoleBinding

    qs = RoleBinding.objects.filter(user=user).select_related('role')
    if channel is not None:
        from django.db.models import Q

        qs = qs.filter(Q(channel=channel) | Q(channel__isnull=True))
    for binding in qs:  # noqa: SIM110
        if capability in (binding.role.capabilities or []):
            return True
    return False


def capabilities_for(user, *, channel=None) -> set[str]:
    """The full set of capabilities `user` has — useful for menu visibility."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return set()
    if getattr(user, 'is_superuser', False):
        return {'__all__'}
    from plugins.installed.rbac.models import RoleBinding

    qs = RoleBinding.objects.filter(user=user).select_related('role')
    if channel is not None:
        from django.db.models import Q

        qs = qs.filter(Q(channel=channel) | Q(channel__isnull=True))
    out: set[str] = set()
    for binding in qs:
        for cap in binding.role.capabilities or []:
            out.add(cap)
    return out


def _held_everywhere(user) -> set[str]:
    """What `user` may do on every channel: a role on one channel says nothing
    about the team, which is the whole store's."""
    from plugins.installed.rbac.models import RoleBinding

    rows = RoleBinding.objects.filter(user=user, channel__isnull=True).select_related('role')
    return {c for binding in rows for c in binding.role.capabilities or []}


def can_manage(user) -> bool:
    """Whether `user` may give roles and switch enforcement.

    Deliberately not `core.authz.check`: in "log only" that passes everyone, so any
    staff member could make themselves admin before roles are enforced.
    """
    if not (user and user.is_authenticated and user.is_active and user.is_staff):
        return False
    return bool(user.is_superuser) or 'team.manage' in _held_everywhere(user)


def may_hand_out(user, capabilities) -> bool:
    """Nobody gives, takes or writes more than they hold themselves."""
    if not can_manage(user):
        return False
    return bool(user.is_superuser) or set(capabilities or []) <= _held_everywhere(user)


def may_give(user, role) -> bool:
    return may_hand_out(user, role.capabilities)


def save_role(*, role, name: str, description: str, capabilities, by) -> Role:  # noqa: F821
    """Write a custom role. Raises ValueError with the reason it cannot be."""
    from django.utils.text import slugify

    from core.audit import record
    from plugins.installed.rbac.models import Role, vocabulary

    name = (name or '').strip()[:120]
    # Changing something takes seeing it: its pages are gated on `.read`.
    sees = {f'{c.partition(".")[0]}.read' for c in capabilities} & set(vocabulary())
    wanted = sorted({*capabilities, *sees})
    if not name:
        raise ValueError('Give the role a name.')
    if not wanted:
        raise ValueError('Tick at least one permission.')
    if unknown := set(wanted) - set(vocabulary()) - set((role and role.capabilities) or []):
        raise ValueError(f'There is no permission called {", ".join(sorted(unknown))}.')
    if not may_hand_out(by, wanted):
        raise ValueError('A role cannot hold a permission you do not have yourself.')
    before = list(role.capabilities or []) if role else []
    if role is None:
        base = slugify(name)[:70] or 'role'
        slug, n = base, 1
        while Role.objects.filter(slug=slug).exists():
            n += 1
            slug = f'{base}-{n}'
        role = Role(slug=slug)
    role.name, role.description = name, (description or '').strip()[:300]
    role.capabilities = wanted
    role.save()
    record(
        event_type='rbac.role_saved',
        actor=by,
        target=f'role/{role.slug}',
        metadata={'before': before, 'after': wanted},
    )
    return role


def delete_role(role, *, by) -> str:
    """Delete a custom role nobody holds; returns why not, or ''."""
    from core.audit import record

    if role.is_system:
        return 'A built-in role cannot be deleted.'
    held = role.bindings.count()
    if held:
        return f'{role.name} is still held by {held}. Take it from them first.'
    slug = role.slug
    role.delete()
    record(event_type='rbac.role_deleted', actor=by, target=f'role/{slug}')
    return ''


def enforcement_refusal(user, mode: str, *, accept: bool = False) -> str:
    """Why `user` may not set this enforcement mode now, or ''.

    Switching roles on shuts out every staff member without one, so it waits until
    each has a role or the person switching says they know (`accept`).
    """
    from core.authz import MODE_ENFORCE, enforcement_mode
    from plugins.installed.rbac.report import staff_without_role

    if mode == enforcement_mode():
        return ''
    if not can_manage(user):
        return 'Only the owner, or an admin by role, can change how roles are enforced.'
    if mode != MODE_ENFORCE or accept:
        return ''
    left = list(staff_without_role()[:6])
    if not left:
        return ''
    names = ', '.join(u.email or u.get_username() for u in left[:5])
    more = ' and others' if len(left) > 5 else ''
    return (
        f'{names}{more} would be shut out: they have no role. Give each one a role under '
        'Roles & users, or switch it on there and say you accept it.'
    )


def grant(user, role_slug: str, *, channel=None, granted_by=None) -> RoleBinding | None:  # noqa: F821
    from core.audit import record
    from plugins.installed.rbac.models import Role, RoleBinding

    role = Role.objects.filter(slug=role_slug).first()
    if not role:
        logger.warning('rbac: unknown role %s', role_slug)
        return None
    binding, created = RoleBinding.objects.get_or_create(
        user=user,
        role=role,
        channel=channel,
        defaults={'granted_by': granted_by},
    )
    if created:
        record(
            event_type='rbac.role_granted',
            actor=granted_by,
            target=f'user/{user.pk}',
            metadata={
                'role': role_slug,
                'channel': getattr(channel, 'slug', None) or str(channel) if channel else None,
            },
        )
    return binding


def revoke(user, role_slug: str, *, channel=None, revoked_by=None) -> int:
    from core.audit import record
    from plugins.installed.rbac.models import RoleBinding

    n, _ = RoleBinding.objects.filter(
        user=user,
        role__slug=role_slug,
        channel=channel,
    ).delete()
    if n:
        record(
            event_type='rbac.role_revoked',
            actor=revoked_by,
            target=f'user/{user.pk}',
            metadata={
                'role': role_slug,
                'channel': getattr(channel, 'slug', None) or str(channel) if channel else None,
                'count': n,
            },
        )
    return n
