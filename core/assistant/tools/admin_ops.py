"""Platform-operations tools — let Linda run the shop, not just read it.

Self-update (status/apply), store config writes, and plugin enable/disable.
All mutations are two-step (`confirmed`); the deployment-mutating ones
(updates.apply, plugins.toggle) are hard-gated and respect the safety boundary
(PROTECTED_PLUGINS, opt-in self-update). Inventory/SEO/etc. stay Worker-
delegated (Linda spawns a skilled Worker) to keep core free of plugin imports.
"""

from __future__ import annotations

import logging

from core.assistant.tools.ecommerce_writes import _require_confirmed, _require_hard_gate
from core.assistant.tools.filesystem import ToolError, ToolResult, tool

logger = logging.getLogger(__name__)


@tool(
    name='updates.status',
    description=(
        'Report what this store runs: version, commit, when it was installed, the backup of '
        'the database made before the last update that changed it, and whether a newer '
        'release is out. Every install learns about new releases from the signed channel '
        '(the answer is the daily check; the dashboard has Check for updates). A git checkout '
        'can apply one; a built image is told the image and commands to take it. Read-only.'
    ),
    scopes=['system.read'],
    schema={'type': 'object', 'properties': {}},
)
def updates_status_tool() -> ToolResult:
    from core.deploys import running_release  # noqa: PLC0415
    from core.updates import platform_update_status  # noqa: PLC0415
    from core.versioning import component_versions  # noqa: PLC0415

    running = running_release()
    status = platform_update_status(fetch=False)
    versions = component_versions()
    output = {'running': _as_json(running), 'platform': status, 'core': versions.get('core')}
    if not running['self_update']:
        return ToolResult(output=output, display=_built_image_summary(running, status))
    available = status.get('available')
    if available == 'yes' and status.get('latest'):
        what = f'{status["latest"]} is out'
    else:
        what = f'Update {available}'
    behind = f', {status["behind"]} behind' if status.get('behind') else ''
    return ToolResult(
        output=output,
        display=f'{what} — deployed {status.get("current")}{behind}.',
    )


def _as_json(running: dict) -> dict:
    """running_release() with its times as ISO text: tool output is stored as JSON (the
    audit trail, Linda's chat history) with no encoder for dates."""
    backup = running['backup']
    return {
        **running,
        'deployed_at': running['deployed_at'].isoformat() if running['deployed_at'] else None,
        'backup': {**backup, 'taken_at': backup['taken_at'].isoformat()} if backup else None,
    }


def _built_image_summary(running: dict, status: dict) -> str:
    """What updates.status says on a store that cannot update itself."""
    parts = [f'Running {running["version"]}']
    if running['commit']:
        parts.append(f' (commit {running["commit_short"]})')
    if running['deployed_at']:
        parts.append(f', installed {running["deployed_at"]:%Y-%m-%d %H:%M} UTC')
    parts.append('. This store cannot update itself.')
    if status.get('available') == 'yes' and status.get('latest'):
        parts.append(f' {status["latest"]} is out.')
        if status.get('path') == 'manual' and status.get('image'):
            parts.append(
                f' To take it, set MORPHEUS_IMAGE={status["image"]}, then run docker compose pull'
                ' and docker compose up -d --no-build.'
            )
        if status.get('breaking') and status.get('migrating_url'):
            parts.append(f' It has upgrade steps: {status["migrating_url"]}.')
    elif status.get('source') == 'none' and status.get('reason'):
        parts.append(f' {status["reason"]}')
    if running['backup']:
        taken = running['backup']['taken_at']
        parts.append(
            f' Database backup from before the last update that changed it: {taken:%Y-%m-%d %H:%M} UTC.'
        )
    return ''.join(parts)


@tool(
    name='updates.apply',
    description=(
        'Apply the pending platform update (git fast-forward + backup + migrate '
        '+ healthcheck + auto-rollback). Only a store that runs from a git checkout can: '
        'check updates.status first. Anywhere else (a built image, like most stores) this '
        'answers that the store updates when a new version is released. '
        'DEPLOYMENT-MUTATING: after the user approves, pass confirmed=True, '
        'hard_gate_ack="YES", and echo="platform update". Requires '
        'MORPHEUS_SELF_UPDATE_ENABLED on the server.'
    ),
    scopes=['system.write'],
    schema={
        'type': 'object',
        'properties': {
            'confirmed': {'type': 'boolean', 'default': False},
            'hard_gate_ack': {'type': 'string', 'default': ''},
            'echo': {'type': 'string', 'default': ''},
        },
    },
    requires_approval=True,
)
def updates_apply_tool(
    *, confirmed: bool = False, hard_gate_ack: str = '', echo: str = ''
) -> ToolResult:
    from core.updates import apply_platform_update, can_self_update  # noqa: PLC0415

    if not can_self_update():
        return ToolResult(
            output={'ok': False, 'status': 'unavailable', 'reason': 'no git checkout'},
            display=(
                "This store can't update itself: it runs from a built image and updates "
                'when a new version is released. There is nothing to apply here.'
            ),
        )
    _require_confirmed(confirmed)
    _require_hard_gate(hard_gate_ack=hard_gate_ack, target_name='platform update', echo=echo)
    result = apply_platform_update(confirm=True)
    return ToolResult(output=result, display=f'Update {result.get("status")}.')


@tool(
    name='settings.set',
    description=(
        'Set a store/app setting: pass `plugin` (the app name, e.g. '
        "'storefront'), `key`, and `value` as text (a list as JSON or "
        "comma-separated, a boolean as 'true'/'false'). The value is read and "
        "checked against the setting's type; settings.describe shows each "
        'setting and whether you may change it. confirmed=True after the user '
        'approves.'
    ),
    scopes=['system.write'],
    schema={
        'type': 'object',
        'properties': {
            'plugin': {'type': 'string'},
            'key': {'type': 'string'},
            'value': {'type': 'string'},
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['plugin', 'key', 'value'],
    },
    requires_approval=True,
)
def settings_set_tool(*, plugin: str, key: str, value: str, confirmed: bool = False) -> ToolResult:
    _require_confirmed(confirmed)
    from plugins import config_schema  # noqa: PLC0415
    from plugins.registry import app_registry  # noqa: PLC0415

    instance = app_registry.get(plugin)
    if instance is None:
        raise ToolError(f'no such plugin: {plugin!r}')
    prop = config_schema.properties(instance).get(key)
    if not config_schema.agent_writable(key, prop):
        raise ToolError(
            f'Only the merchant can change {plugin}.{key}, on the dashboard. Nothing was changed.'
        )
    warnings: list[str] = []
    if prop is None or not config_schema.known_type(prop):
        # Not a setting the app declares (or of a type the schema does not
        # name): stored as before, with a warning, so nothing accepted before
        # v0.173.0 is refused.
        coerced = _legacy_coerce(value)
        warnings.append(
            f'{plugin} does not declare {key!r} as a setting of a known type; stored as given.'
        )
        logger.warning(
            'settings.set: %s.%s is not a declared setting; stored as given', plugin, key
        )
    else:
        try:
            coerced = config_schema.clean(key, prop, value)
        except config_schema.SettingError as e:
            raise ToolError(f'{plugin}: {e}. Nothing was changed.') from e
    try:
        instance.set_config(key, coerced)
    except Exception as e:  # noqa: BLE001
        raise ToolError(f'could not set {plugin}.{key}: {e}') from e
    return ToolResult(
        output={'plugin': plugin, 'key': key, 'value': coerced, 'warnings': warnings},
        display=f'Set {plugin}.{key} = {coerced!r}.',
    )


def _legacy_coerce(value: str) -> object:
    """The pre-v0.173.0 reading of an undeclared setting: true/false, digits."""
    low = value.strip().lower()
    if low in ('true', 'false'):
        return low == 'true'
    if value.strip().lstrip('-').isdigit():
        return int(value.strip())
    return value


@tool(
    name='plugins.toggle',
    description=(
        'Switch an app on or off for the whole store: every web and background '
        'worker follows at its next request or task; its scheduled jobs and GraphQL '
        'fields change at the next restart. HARD-GATED; '
        'refuses a protected app, an app another app that is on needs, and an app '
        'whose own requirements are off. Pass `plugin`, `enabled` (bool), '
        'confirmed=True, hard_gate_ack="YES", and echo=<the app name typed back>.'
    ),
    scopes=['system.write'],
    schema={
        'type': 'object',
        'properties': {
            'plugin': {'type': 'string'},
            'enabled': {'type': 'boolean'},
            'confirmed': {'type': 'boolean', 'default': False},
            'hard_gate_ack': {'type': 'string', 'default': ''},
            'echo': {'type': 'string', 'default': ''},
        },
        'required': ['plugin', 'enabled'],
    },
    requires_approval=True,
)
def plugins_toggle_tool(
    *,
    plugin: str,
    enabled: bool,
    confirmed: bool = False,
    hard_gate_ack: str = '',
    echo: str = '',
) -> ToolResult:
    _require_confirmed(confirmed)
    if not enabled:
        from core.safety import protection_reason  # noqa: PLC0415

        reason = protection_reason(plugin)
        if reason:
            raise ToolError(f'{plugin!r} is protected and cannot be disabled ({reason}). Refused.')
    _require_hard_gate(hard_gate_ack=hard_gate_ack, target_name=plugin, echo=echo)
    from plugins.services import AppSwitchRefused, set_enabled  # noqa: PLC0415

    try:
        switch = set_enabled(plugin, bool(enabled), actor='linda')
    except AppSwitchRefused as e:
        raise ToolError(f'{e} Refused.') from e
    state = 'on' if enabled else 'off'
    return ToolResult(
        output={'plugin': plugin, 'enabled': bool(enabled)},
        display=f'{switch.label} is {state} across the store.',
    )


@tool(
    name='theme.activate',
    description=(
        'Switch the active storefront theme by name. SITE-WIDE change — after '
        'the user approves, pass confirmed=True, hard_gate_ack="YES", and '
        'echo=<the theme name typed back>.'
    ),
    scopes=['system.write'],
    schema={
        'type': 'object',
        'properties': {
            'theme': {'type': 'string'},
            'confirmed': {'type': 'boolean', 'default': False},
            'hard_gate_ack': {'type': 'string', 'default': ''},
            'echo': {'type': 'string', 'default': ''},
        },
        'required': ['theme'],
    },
    requires_approval=True,
)
def theme_activate_tool(
    *, theme: str, confirmed: bool = False, hard_gate_ack: str = '', echo: str = ''
) -> ToolResult:
    _require_confirmed(confirmed)
    _require_hard_gate(hard_gate_ack=hard_gate_ack, target_name=theme, echo=echo)
    from themes.models import ThemeConfig  # noqa: PLC0415
    from themes.registry import theme_registry  # noqa: PLC0415

    if theme_registry.get(theme) is None:
        discovered = sorted(t.name for t in theme_registry.all_themes())
        raise ToolError(f'theme {theme!r} not found among {discovered}')
    errors = theme_registry.validate_active_theme_for(theme)
    if errors:
        raise ToolError('; '.join(errors))
    row, _ = ThemeConfig.objects.get_or_create(theme_name=theme)
    row.is_active = True
    row.save()  # ThemeConfig.save() deactivates the others
    theme_registry.set_active(theme)
    return ToolResult(output={'active_theme': theme}, display=f'Activated theme {theme}.')


#: Where each brand image shows, as Linda tells it.
_BRAND_USES = {
    'logo': "the shop header, invoices, emails and the page's structured data",
    'symbol': 'where the theme draws a small mark, the home-screen icon and the installed app',
    'favicon': 'the browser tab (the symbol stands in while it is empty)',
}


@tool(
    name='store.brand',
    description=(
        "The store's brand images (read-only): its logo, its square symbol and its "
        'browser icon, with the address of each one that is set and where it shows. '
        'store.set_brand_image changes one.'
    ),
    scopes=['system.read'],
    schema={'type': 'object', 'properties': {}},
)
def store_brand_tool() -> ToolResult:
    from core import brand as brand_images  # noqa: PLC0415

    current = brand_images.brand()
    urls = {'logo': current.logo_url, 'symbol': current.symbol_url}
    images = []
    for kind, label in brand_images.KINDS.items():
        if kind == 'favicon':
            # The tab icon reads as the symbol while no icon of its own is set.
            own = current.icon_url if current.icon_url != current.symbol_url else ''
            images.append({'kind': kind, 'label': label, 'url': own, 'shows': _BRAND_USES[kind]})
            continue
        images.append({'kind': kind, 'label': label, 'url': urls[kind], 'shows': _BRAND_USES[kind]})
    have = [i['label'] for i in images if i['url']]
    return ToolResult(
        output={'store': current.name, 'images': images},
        display=('Set: ' + ', '.join(have))
        if have
        else 'No brand image is set; the theme shows its own.',
    )


@tool(
    name='store.facts',
    description=(
        "The store's facts as agents and AI crawlers read them (read-only): contact, "
        'currency, returns, where it ships and how long delivery takes, payment methods '
        'and guest checkout. Each comes from the settings of the app that owns it; a fact '
        'whose setting is empty is not listed.'
    ),
    scopes=['system.read'],
    schema={'type': 'object', 'properties': {}},
)
def store_facts_tool() -> ToolResult:
    from core.store_facts import collect  # noqa: PLC0415

    facts = collect()
    return ToolResult(
        output={'facts': facts},
        display='; '.join(f'{f["label"]}: {f["value"]}' for f in facts)
        or 'No store facts are set.',
    )


@tool(
    name='store.today',
    description=(
        'What waits for the merchant today (read-only), the list on the dashboard home: '
        'orders to ship, payments to confirm, returns, unread mail and chats, low stock, '
        'reviews and so on, each with its count and the page that lists them. Nothing '
        'waiting is an empty list.'
    ),
    scopes=['system.read'],
    schema={'type': 'object', 'properties': {}},
)
def store_today_tool(*, agent=None, context=None) -> ToolResult:
    from core import today  # noqa: PLC0415

    context = context or {}
    rows = today.collect(context.get('user'), scopes=context.get('scopes'))
    return ToolResult(
        output={
            'waiting': [
                {k: r[k] for k in ('count', 'label', 'hint', 'url') if r.get(k)} for r in rows
            ]
        },
        display='; '.join(f'{r["count"]} {r["label"]}' for r in rows) or 'Nothing waits.',
    )


@tool(
    name='store.set_brand_image',
    description=(
        "Set or remove one of the store's brand images. `kind` is logo, symbol or favicon. "
        "`source` is the address of an image already in this store's media (for example "
        'one in the media library, /media/…); it is copied, and a file from another site '
        'is never fetched. Pass remove=true to take the image off instead. An SVG must be '
        'a plain drawing. confirmed=True after the user approves.'
    ),
    scopes=['system.write'],
    schema={
        'type': 'object',
        'properties': {
            'kind': {'type': 'string', 'enum': ['logo', 'symbol', 'favicon']},
            'source': {'type': 'string'},
            'remove': {'type': 'boolean', 'default': False},
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['kind'],
    },
    requires_approval=True,
)
def store_set_brand_image_tool(
    *, kind: str, source: str = '', remove: bool = False, confirmed: bool = False
) -> ToolResult:
    _require_confirmed(confirmed)
    from core import brand as brand_images  # noqa: PLC0415

    label = brand_images.KINDS.get(kind, kind)
    try:
        if remove:
            had = brand_images.clear(kind)
            said = f'Removed the {label.lower()}.' if had else f'No {label.lower()} was set.'
            return ToolResult(output={'kind': kind, 'url': '', 'removed': had}, display=said)
        if not (source or '').strip():
            raise ToolError('Pass `source`, or remove=true. Nothing was changed.')
        url = brand_images.set_from_media(kind, source)
    except brand_images.BrandImageError as refused:
        raise ToolError(f'{refused} Nothing was changed.') from refused
    return ToolResult(
        output={'kind': kind, 'url': url, 'removed': False},
        display=f'Set the {label.lower()}: it now shows in {_BRAND_USES[kind]}.',
    )


def _theme_properties(theme) -> dict:
    return (theme.get_config_schema() or {}).get('properties') or {}


@tool(
    name='theme.describe',
    description=(
        "Describe the active storefront theme's settings (read-only): for each, its "
        'type, allowed values, default and current value, and whether you may change '
        'it with theme.set.'
    ),
    scopes=['system.read'],
    schema={'type': 'object', 'properties': {}},
)
def theme_describe_tool() -> ToolResult:
    from plugins import config_schema  # noqa: PLC0415
    from themes.registry import theme_registry  # noqa: PLC0415

    theme = theme_registry.active
    if theme is None:
        return ToolResult(
            output={'theme': None, 'label': '', 'settings': []}, display='No active theme.'
        )
    entries = config_schema.describe_settings(_theme_properties(theme), theme.get_config())
    return ToolResult(
        output={'theme': theme.name, 'label': theme.label, 'settings': entries},
        display=f'{len(entries)} setting(s) for the {theme.label} theme',
    )


@tool(
    name='theme.set',
    description=(
        'Change one setting of the active storefront theme: pass `key` and `value` as '
        "text, read and checked against the setting's type. theme.describe lists them. "
        'confirmed=True after the user approves.'
    ),
    scopes=['system.write'],
    schema={
        'type': 'object',
        'properties': {
            'key': {'type': 'string'},
            'value': {'type': 'string'},
            'confirmed': {'type': 'boolean', 'default': False},
        },
        'required': ['key', 'value'],
    },
    requires_approval=True,
)
def theme_set_tool(*, key: str, value: str, confirmed: bool = False) -> ToolResult:
    _require_confirmed(confirmed)
    from plugins import config_schema  # noqa: PLC0415
    from themes.registry import theme_registry  # noqa: PLC0415

    theme = theme_registry.active
    if theme is None:
        raise ToolError('No active theme. Nothing was changed.')
    prop = _theme_properties(theme).get(key)
    if prop is None:
        # A theme has no settings it does not declare, so an unknown key is a typo.
        raise ToolError(
            f'The {theme.label} theme has no setting {key!r}; theme.describe lists them. '
            'Nothing was changed.'
        )
    if not config_schema.agent_writable(key, prop):
        raise ToolError(
            f'Only the merchant can change the theme setting {key}, on the dashboard. '
            'Nothing was changed.'
        )
    try:
        coerced = config_schema.clean(key, prop, value)
    except config_schema.SettingError as e:
        raise ToolError(f'{theme.label} theme: {e}. Nothing was changed.') from e
    theme.set_config(key, coerced)
    return ToolResult(
        output={'theme': theme.name, 'key': key, 'value': coerced},
        display=f'Set the {theme.label} theme setting {key} = {coerced!r}.',
    )


# workflows.run migrated to plugins/installed/workflows/agent_tools.py (boundary
# ratchet) — Linda sources it by name via tools/__init__.py `_migrated_names`.
