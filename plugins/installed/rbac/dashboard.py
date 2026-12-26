"""Roles & users: who holds which role, the roles themselves, and enforcement."""

from __future__ import annotations

import uuid
from functools import wraps

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.authz import MODE_ENFORCE, MODE_LOG, MODE_OFF, enforcement_mode, require_capability

#: Why Linda has no tool for these (scripts/check_agent_coverage.py).
AGENT_TOOLS = {
    'role_grant': "none: who may do what in the store is the merchant's to decide",
    'role_revoke': "none: who may do what in the store is the merchant's to decide",
    'role_edit': "none: who may do what in the store is the merchant's to decide",
    'role_delete': "none: who may do what in the store is the merchant's to decide",
    'enforcement_set': "none: whether roles deny anything is the merchant's to decide",
}

ROLES_PAGE = '/dashboard/apps/rbac/roles/'

_VERBS = {'read': 'See', 'write': 'Change', 'refund': 'Refund', 'manage': 'Manage'}
_AREAS = {'cms': 'Pages and journal', 'crm': 'Customers', 'seo': 'SEO', 'b2b': 'B2B'}


def _manager_only(view):
    """Refuses whoever may not manage the team, in every enforcement mode."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        from plugins.installed.rbac.services import can_manage

        if not can_manage(request.user):
            return HttpResponseForbidden('Only the owner, or an admin by role, can manage roles.')
        return view(request, *args, **kwargs)

    return wrapped


def _manager_or(capability: str):
    """Opens for whoever may manage the team, and for whoever holds ``capability``."""

    def decorator(view):
        guarded = require_capability(capability)(view)

        @wraps(view)
        def wrapped(request, *args, **kwargs):
            from plugins.installed.rbac.services import can_manage

            opened = view if can_manage(request.user) else guarded
            return opened(request, *args, **kwargs)

        wrapped.required_capability = f'team.manage|{capability}'  # what the menu asks
        return wrapped

    return decorator


def _label(capability: str) -> str:
    area, _, verb = capability.partition('.')
    return f'{_VERBS.get(verb, verb)} {_area(area)}'


def _area(area: str) -> str:
    label = _AREAS.get(area, area.replace('_', ' '))
    return label if label.isupper() else label.lower()


def _summary(capabilities) -> str:
    """ "Change catalog, orders. Refund orders. See analytics." Seeing what one may
    change goes without saying."""
    held = set(capabilities or [])
    by_verb: dict[str, list] = {}
    for capability in sorted(held):
        area, _, verb = capability.partition('.')
        if verb == 'read' and f'{area}.write' in held:
            continue
        by_verb.setdefault(verb, []).append(_area(area))
    order = ['write', 'refund', 'manage', 'read']
    return ' '.join(
        f'{_VERBS.get(verb, verb)} {", ".join(by_verb[verb])}.'
        for verb in sorted(by_verb, key=lambda v: order.index(v) if v in order else len(order))
    )


@staff_member_required
@_manager_or('system.write')
def roles_page(request):
    from core.models import StoreChannel
    from plugins.installed.rbac.models import Role
    from plugins.installed.rbac.report import DAYS, staff_without_role, would_deny
    from plugins.installed.rbac.services import can_manage, may_give

    manage = can_manage(request.user)
    roles = list(Role.objects.prefetch_related('bindings'))
    givable = {role.pk for role in roles if manage and may_give(request.user, role)}
    people = []
    staff = (
        get_user_model()
        .objects.filter(is_staff=True, is_active=True)
        .prefetch_related('role_bindings__role', 'role_bindings__channel')
        .order_by('-is_superuser', 'email')
    )
    for user in staff:
        bindings = list(user.role_bindings.all())
        people.append(
            {
                'user': user,
                'bindings': [{'row': b, 'removable': b.role_id in givable} for b in bindings],
            }
        )
    channels = list(StoreChannel.objects.order_by('name'))
    lost = would_deny()
    for person in lost:
        for row in person['capabilities']:
            row['label'] = _label(row['capability'])
    return render(
        request,
        'rbac/roles.html',
        {
            'people': people,
            'roles': [
                {
                    'row': role,
                    'summary': _summary(role.capabilities),
                    'held': len(role.bindings.all()),
                    'editable': not role.is_system and role.pk in givable,
                }
                for role in roles
            ],
            'givable': [role for role in roles if role.pk in givable],
            'channels': channels if len(channels) > 1 else [],
            'can_manage': manage,
            'mode': enforcement_mode(),
            'lost': lost,
            'lost_days': DAYS,
            'without_role': list(staff_without_role()),
            'active_nav': 'settings',
        },
    )


@staff_member_required
@require_POST
@_manager_only
def role_grant(request, user_id):
    from core.models import StoreChannel
    from plugins.installed.rbac.models import Role
    from plugins.installed.rbac.services import grant, may_give

    user = get_object_or_404(get_user_model(), pk=user_id, is_staff=True, is_active=True)
    role = Role.objects.filter(slug=request.POST.get('role') or '').first()
    channel = None
    if asked := (request.POST.get('channel') or '').strip():
        try:
            channel = StoreChannel.objects.filter(pk=uuid.UUID(asked)).first()
        except ValueError:
            channel = None
        if channel is None:
            messages.error(request, 'That channel does not exist.')
            return redirect(ROLES_PAGE)
    if role is None:
        messages.error(request, 'Choose a role.')
    elif not may_give(request.user, role):
        messages.error(request, f'{role.name} can do more than you can, so you cannot give it.')
    else:
        grant(user, role.slug, channel=channel, granted_by=request.user)
        messages.success(request, f'{user.email} is now {role.name}.')
    return redirect(ROLES_PAGE)


@staff_member_required
@require_POST
@_manager_only
def role_revoke(request, binding_id):
    from plugins.installed.rbac.models import RoleBinding
    from plugins.installed.rbac.services import may_give, revoke

    binding = get_object_or_404(
        RoleBinding.objects.select_related('user', 'role', 'channel'), pk=binding_id
    )
    if not may_give(request.user, binding.role):
        messages.error(
            request, f'{binding.role.name} can do more than you can, so you cannot take it away.'
        )
    else:
        revoke(binding.user, binding.role.slug, channel=binding.channel, revoked_by=request.user)
        messages.success(request, f'{binding.user.email} is no longer {binding.role.name}.')
    return redirect(ROLES_PAGE)


def _editable_or_403(request, role_id):
    from plugins.installed.rbac.models import Role
    from plugins.installed.rbac.services import may_give

    role = get_object_or_404(Role, pk=role_id)
    if role.is_system:
        return None, HttpResponseForbidden('A built-in role cannot be changed.')
    if not may_give(request.user, role):
        return None, HttpResponseForbidden('This role can do more than you can.')
    return role, None


@staff_member_required
@_manager_only
def role_edit(request, role_id=None):
    from plugins.installed.rbac.models import vocabulary
    from plugins.installed.rbac.services import may_hand_out, save_role

    role = None
    if role_id is not None:
        role, refused = _editable_or_403(request, role_id)
        if refused is not None:
            return refused
    chosen = list(role.capabilities or []) if role else []
    error = ''
    if request.method == 'POST':
        chosen = request.POST.getlist('capabilities')
        try:
            saved = save_role(
                role=role,
                name=request.POST.get('name', ''),
                description=request.POST.get('description', ''),
                capabilities=chosen,
                by=request.user,
            )
        except ValueError as e:
            error = str(e)
        else:
            messages.success(request, f'Role {saved.name} saved.')
            return redirect(ROLES_PAGE)
    areas: dict[str, list] = {}
    for capability in vocabulary():
        area = capability.partition('.')[0]
        areas.setdefault(_AREAS.get(area, area.replace('_', ' ').capitalize()), []).append(
            {
                'key': capability,
                'label': _VERBS.get(capability.partition('.')[2], capability),
                'on': capability in chosen,
                'yours': may_hand_out(request.user, [capability]),
            }
        )
    return render(
        request,
        'rbac/role_form.html',
        {
            'role': role,
            'name': request.POST.get('name', role.name if role else ''),
            'description': request.POST.get('description', role.description if role else ''),
            'areas': areas,
            'error': error,
            'active_nav': 'settings',
        },
    )


@staff_member_required
@require_POST
@_manager_only
def role_delete(request, role_id):
    from plugins.installed.rbac.services import delete_role

    role, refused = _editable_or_403(request, role_id)
    if refused is not None:
        return refused
    name = role.name
    if why := delete_role(role, by=request.user):
        messages.error(request, why)
    else:
        messages.success(request, f'Role {name} deleted.')
    return redirect(ROLES_PAGE)


@staff_member_required
@require_POST
@_manager_only
def enforcement_set(request):
    from core.audit import record
    from plugins.installed.rbac.services import enforcement_refusal
    from plugins.registry import app_registry

    mode = request.POST.get('mode') or ''
    if mode not in (MODE_OFF, MODE_LOG, MODE_ENFORCE):
        messages.error(request, 'Choose how roles apply.')
        return redirect(ROLES_PAGE)
    if why := enforcement_refusal(request.user, mode, accept=bool(request.POST.get('accept'))):
        messages.error(request, why)
        return redirect(ROLES_PAGE)
    before = enforcement_mode()
    app_registry.get('rbac').set_config('enforcement_mode', mode)
    record(
        event_type='rbac.enforcement_changed',
        actor=request.user,
        target='rbac/enforcement',
        metadata={'before': before, 'after': mode},
        severity='warning',
    )
    messages.success(request, 'Saved how roles apply.')
    return redirect(ROLES_PAGE)
