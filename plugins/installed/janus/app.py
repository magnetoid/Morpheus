"""janus app manifest — Settings → AI → Janus.

The merchant's controls for Janus, the engine behind Linda. The engine itself is
core (``core/assistant/janus_engine.py``) and reads these values through
``core/assistant/janus_settings.py``, so core never imports this app. This app
owns only the settings page and the config schema.
"""

from __future__ import annotations

from morpheus.app import Plugin
from plugins.contributions import DashboardPage


class JanusPlugin(Plugin):
    name = 'janus'
    label = 'Janus'
    version = '1.0.0'
    description = (
        'Settings for Janus, the engine behind Linda: switch Linda on or off, choose '
        'the model, cap tool steps and turn time, add standing instructions, toggle '
        'the bundled store skills and web search, review what Linda has learned, see '
        'which Janus build runs and whether GitHub has a newer one, and test the connection.'
    )
    has_models = False
    # The only place Linda can be switched back on or re-pinned to a provider.
    # Disabling the app would silently revert every setting to its default.
    protected = True
    # Surfaced as Settings → AI → Janus, not as an installable app.
    system = True

    def get_config_schema(self) -> dict:
        # `max_tool_turns` and `turn_timeout_s` deliberately carry no schema
        # default: an unset value must fall through to the engine's own default
        # (and LINDA_JANUS_TIMEOUT_S), not be pinned by this schema.
        return {
            'type': 'object',
            'properties': {
                'enabled': {'type': 'boolean', 'default': True},
                'model_source': {
                    'type': 'string',
                    'enum': ['store', 'custom'],
                    'default': 'store',
                    'x-agent-writable': False,
                },
                'provider': {'type': 'string', 'default': '', 'x-agent-writable': False},
                'model': {'type': 'string', 'default': '', 'x-agent-writable': False},
                'base_url': {'type': 'string', 'default': '', 'x-agent-writable': False},
                'api_key': {
                    'type': 'string',
                    'format': 'password',
                    'default': '',
                    'x-agent-writable': False,
                },
                'max_tool_turns': {'type': 'integer', 'minimum': 1, 'maximum': 60},
                'turn_timeout_s': {'type': 'integer', 'minimum': 10, 'maximum': 300},
                'extra_instructions': {'type': 'string', 'default': '', 'x-agent-writable': False},
                'bundled_skills': {'type': 'boolean', 'default': True},
                'learning': {'type': 'boolean', 'default': True},
                'web_search': {'type': 'boolean', 'default': True},
                'email_unseen_answers': {'type': 'boolean', 'default': False},
                # 'on': store tools load on request (Janus's tool search); the
                # default since v0.204.0, as janus_settings.DEFAULT_TOOL_SEARCH.
                'tool_search': {'type': 'string', 'enum': ['off', 'on'], 'default': 'on'},
                'fallback_providers': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'default': [],
                    'x-agent-writable': False,
                },
                'reasoning_effort': {
                    'type': 'string',
                    'enum': ['low', 'medium', 'high'],
                    'default': 'low',
                },
            },
        }

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Janus',
                # Not 'settings': /dashboard/apps/<app>/settings/ is the legacy
                # settings-panel deep link and wins the route, so a page there
                # is unreachable.
                slug='engine',
                view='plugins.installed.janus.views.settings_view',
                icon='cpu',
                section='ai',
                order=15,
                nav='settings',
                hint='Linda’s engine: provider, limits, standing instructions',
            ),
        ]
