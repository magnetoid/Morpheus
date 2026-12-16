"""The store tools most questions need, named in the prompt with their arguments.

With tool search on, a store tool costs two model calls before it runs: one to find
it and one to read its arguments, each resending the whole conversation. "Any orders
today?" took four calls where two do. These few are listed in the prompt instead, so
she runs them straight away; everything else is still found on request.

The lines are built from the tools themselves, so an argument can never drift from
what the tool takes. They promise nothing: each call passes the same gates at the
store's edge (``core/assistant/gates.py``).
"""

from __future__ import annotations

from typing import Any

#: The everyday reads, and the two ways she hands the turn back to the merchant.
#: Each line is in every call of every chat, so a tool belongs here only when most
#: stores ask for it most days.
NAMES = (
    'analytics.summary',
    'analytics.top_products',
    'orders.search',
    'orders.summary',
    'products.search',
    'products.get',
    'inventory.low_stock_report',
    'customers.search',
    'reviews.list_pending',
    'help.read',
    'assistant.ask',
    'dashboard.navigate',
)

_HEADING = (
    'EVERYDAY TOOLS\n'
    'You need not look these up: run them with `tool_call` at once, without '
    '`tool_search` or `tool_describe` (* marks an argument they need).\n'
)


def offered(*, user: Any, mode: str) -> list:
    """The ones this person has in this mode, in the order above."""
    from core.assistant.activity import _store_tools
    from core.assistant.gates import linda_tool, person_scopes
    from core.assistant.modes import filter_tools_by_mode

    by_name: dict[str, Any] = {}
    for tool in _store_tools():
        by_name.setdefault(tool.name, tool)
    profile = set(person_scopes(user))
    tools = [
        by_name[name]
        for name in NAMES
        if name in by_name
        and linda_tool(by_name[name])
        and set(getattr(by_name[name], 'scopes', None) or []) <= profile
    ]
    return filter_tools_by_mode(tools, mode)


def _line(tool) -> str:
    from core.assistant.activity import _STORE_PREFIX, _sanitised

    schema = tool.schema or {}
    required = set(schema.get('required') or [])
    args = []
    for name, spec in (schema.get('properties') or {}).items():
        choices = spec.get('enum') if isinstance(spec, dict) else None
        text = f'{name}*' if name in required else name
        if choices and len(choices) <= 6:
            text += f': {"|".join(str(c) for c in choices)}'
        args.append(text)
    return f'  • {_STORE_PREFIX}{_sanitised(tool.name)}({", ".join(args)})'


def prompt(*, user: Any, mode: str) -> str:
    tools = offered(user=user, mode=mode)
    return _HEADING + '\n'.join(_line(t) for t in tools) + '\n' if tools else ''
