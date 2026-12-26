"""Linda's tools for the storefront's navigation menus."""

# ruff: noqa: PLC0415 — model imports are lazy (load-order safe).
from __future__ import annotations

from morpheus.core import ToolError, ToolResult, tool


def _menu(key: str):
    from plugins.installed.cms.models import Menu

    row = Menu.objects.filter(key=(key or '').strip()).first()
    if row is None:
        raise ToolError(f'No menu has the key {key!r}.')
    return row


def _row(menu) -> dict:
    return {
        'key': menu.key,
        'label': menu.label,
        'is_active': menu.is_active,
        'items': [
            {
                'id': str(i.pk),
                'label': i.label,
                'url': i.url,
                'kind': i.kind,
                'new_tab': i.target == '_blank',
                'under': str(i.parent_id) if i.parent_id else None,
            }
            for i in menu.items.order_by('order', 'id')
        ],
    }


def _done(menu, said: str) -> ToolResult:
    from plugins.installed.cms.services import forget_menus

    forget_menus()
    return ToolResult(output=_row(menu), display=said)


def _item(menu, item_id: str):
    for row in menu.items.all():
        if str(row.pk) == str(item_id):
            return row
    raise ToolError(f'The menu {menu.key} has no item with the id {item_id}.')


@tool(
    name='cms.menus',
    description=(
        "The storefront's navigation menus and their items, with the ids the other menu tools "
        'take. The shop shows the menus with the keys header and mobile; the Hyper theme also '
        "shows footer, as a column of links under the menu's label."
    ),
    scopes=['cms.read'],
    schema={'type': 'object', 'properties': {}},
)
def menus_tool() -> ToolResult:
    from plugins.installed.cms.models import Menu

    rows = [_row(m) for m in Menu.objects.prefetch_related('items')]
    return ToolResult(output={'menus': rows}, display=f'{len(rows)} menu(s)')


@tool(
    name='cms.save_menu',
    description='Create a menu, or rename one or switch it on or off.',
    scopes=['cms.write'],
    schema={
        'type': 'object',
        'properties': {
            'key': {
                'type': 'string',
                'description': 'The shop shows header and mobile (Hyper: footer too).',
            },
            'new_key': {'type': 'string'},
            'label': {'type': 'string'},
            'is_active': {'type': 'boolean'},
        },
        'required': ['key'],
    },
    requires_approval=True,
)
def save_menu_tool(
    *, key: str, new_key: str = '', label: str = '', is_active: bool | None = None
) -> ToolResult:
    from django.utils.text import slugify

    from plugins.installed.cms.models import Menu

    key = slugify(key)[:80]
    menu = Menu.objects.filter(key=key).first()
    if menu is None:
        if not key or not label.strip():
            raise ToolError('A new menu needs a key and a label.')
        menu = Menu(key=key)
    if new_key:
        wanted = slugify(new_key)[:80]
        if not wanted or Menu.objects.filter(key=wanted).exclude(pk=menu.pk).exists():
            raise ToolError(f'The key {new_key!r} cannot be used, or another menu has it.')
        menu.key = wanted
    if label.strip():
        menu.label = label.strip()[:120]
    if is_active is not None:
        menu.is_active = is_active
    menu.save()
    return _done(menu, f'Saved the menu {menu.label}')


@tool(
    name='cms.save_menu_item',
    description=(
        'Add an item to a menu, or change or move one by the id cms.menus gives. Only the '
        'fields given change.'
    ),
    scopes=['cms.write'],
    schema={
        'type': 'object',
        'properties': {
            'menu': {'type': 'string', 'description': "The menu's key."},
            'item_id': {'type': 'string', 'description': 'Left out, a new item.'},
            'label': {'type': 'string'},
            'url': {'type': 'string', 'description': 'Like /journal/ or https://…'},
            'kind': {
                'type': 'string',
                'enum': ['link', 'mega_categories', 'mega_topics', 'mega_authors'],
                'description': 'A mega kind opens a panel of categories, topics or authors.',
            },
            'new_tab': {'type': 'boolean'},
            'position': {'type': 'integer', 'minimum': 1, 'description': '1 is first.'},
        },
        'required': ['menu'],
    },
    requires_approval=True,
)
def save_menu_item_tool(
    *,
    menu: str,
    item_id: str = '',
    label: str | None = None,
    url: str | None = None,
    kind: str | None = None,
    new_tab: bool | None = None,
    position: int | None = None,
) -> ToolResult:
    from django.db import transaction

    from plugins.installed.cms.agent_tools import _link
    from plugins.installed.cms.models import MenuItem

    owner = _menu(menu)
    if item_id:
        item = _item(owner, item_id)
    else:
        if not (label or '').strip():
            raise ToolError('A new item needs a label.')
        item = MenuItem(menu=owner)
    if (label or '').strip():
        item.label = label.strip()[:120]
    if url is not None:
        item.url = _link(url, 500)
    if kind is not None:
        if kind not in dict(MenuItem.KIND_CHOICES):
            raise ToolError(f'{kind!r} is not a kind of menu item.')
        item.kind = kind
    if new_tab is not None:
        item.target = '_blank' if new_tab else '_self'
    with transaction.atomic():
        siblings = [
            s
            for s in owner.items.filter(parent_id=item.parent_id).order_by('order', 'id')
            if s.pk != item.pk
        ]
        if not item_id:
            item.order = (siblings[-1].order + 10) if siblings else 10
        item.save()
        if position is not None:
            siblings.insert(max(0, int(position) - 1), item)
            for n, row in enumerate(siblings, start=1):
                row.order = n * 10
            MenuItem.objects.bulk_update(siblings, ['order'])
    return _done(owner, f'Saved {item.label} in {owner.label}')


@tool(
    name='cms.remove_menu_item',
    description='Take an item, and any items under it, out of a menu.',
    scopes=['cms.write'],
    schema={
        'type': 'object',
        'properties': {'menu': {'type': 'string'}, 'item_id': {'type': 'string'}},
        'required': ['menu', 'item_id'],
    },
    requires_approval=True,
)
def remove_menu_item_tool(*, menu: str, item_id: str) -> ToolResult:
    owner = _menu(menu)
    item = _item(owner, item_id)
    item.delete()
    return _done(owner, f'Took {item.label} out of {owner.label}')


@tool(
    name='cms.delete_menu',
    description='Delete a menu and its items for good.',
    scopes=['cms.write'],
    schema={'type': 'object', 'properties': {'key': {'type': 'string'}}, 'required': ['key']},
    requires_approval=True,
)
def delete_menu_tool(*, key: str) -> ToolResult:
    from plugins.installed.cms.services import forget_menus

    menu = _menu(key)
    menu.delete()
    forget_menus()
    return ToolResult(output={'deleted': key}, display=f'Deleted the menu {menu.label}')
