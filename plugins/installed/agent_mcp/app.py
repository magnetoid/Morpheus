"""agent_mcp plugin manifest."""

from __future__ import annotations

import logging

from morpheus.app import Plugin
from plugins.contributions import DashboardPage, SettingsPanel

logger = logging.getLogger('morpheus.agent_mcp')


class AgentMcpPlugin(Plugin):
    name = 'agent_mcp'
    label = 'Agent gateway'
    version = '0.2.0'
    description = (
        'Multi-protocol agent gateway. Four Shopify-shaped MCP servers '
        '(storefront / cart / checkout / admin), Universal Commerce '
        'Protocol discovery manifest, and Trusted Agent Protocol / '
        'Mastercard Verifiable Intent middleware for Cloudflare-signed '
        'agent traffic. External AI clients (Claude, ChatGPT, Comet, '
        'Gemini) discover and transact without per-vendor integrations.'
    )
    has_models = False

    def ready(self) -> None:
        self.register_urls(
            'plugins.installed.agent_mcp.urls',
            prefix='mcp/',
            namespace='agent_mcp',
        )
        self.register_urls(
            'plugins.installed.agent_mcp.urls_well_known',
            prefix='.well-known/',
            namespace='agent_mcp_well_known',
        )
        # External agents talk to Janus (ADR 0039): askJanus / janusTurn. The MCP
        # tools janus.ask / janus.reply are listed by the admin server itself.
        self.register_graphql_extension('plugins.installed.agent_mcp.graphql_janus')
        self.register_celery_tasks('plugins.installed.agent_mcp.tasks')
        # Stamp the verified agent id onto orders it placed — the manifest
        # advertises order.metadata.agent_id "persisted on checkout"; this is
        # what makes that true (was previously unwired). Disable-safe: the hook
        # bus skips this handler when agent_mcp is off (ADR 0024).
        from morpheus.core import events

        self.register_hook(events.ORDER_PLACED, self.on_order_placed, priority=20)
        # /agents.md endpoints section — agent_mcp owns the MCP/UCP surfaces, so
        # it advertises them. Disable agent_mcp → the section (and the endpoints)
        # both vanish; the bus skips this handler when the plugin is off.
        self.register_hook(
            events.AGENT_READINESS_SECTIONS, self.on_agent_readiness_sections, priority=10
        )

    def on_order_placed(self, order=None, **kwargs):
        if order is None:
            return
        from plugins.installed.agent_mcp.middleware import stamp_order_with_agent

        stamp_order_with_agent(order)

    def on_agent_readiness_sections(self, value, **kwargs):
        """Contribute the agent-transaction endpoints to /agents.md."""
        from morpheus.core import site_base_url

        base = site_base_url().rstrip('/')
        body = (
            'This store speaks MCP (JSON-RPC 2.0), the Universal Commerce '
            'Protocol, and the Trusted Agent Protocol.\n\n'
            '**MCP servers**\n'
            f'- Storefront (catalog reads): `POST {base}/mcp/storefront/v1/`\n'
            f'- Cart (the storefront reads plus a cart): `POST {base}/mcp/cart/v1/`\n'
            f'- Checkout (the cart plus a checkout quote): `POST {base}/mcp/checkout/v1/`\n'
            f'- Admin (the merchant tool catalog): `POST {base}/mcp/admin/v1/`\n'
            f'- Manifest: `{base}/mcp/v1/manifest.json` · Health: `{base}/mcp/v1/health/`\n\n'
            "**Ask the store's own agent (Janus)**\n"
            '- MCP tools `janus.ask` / `janus.reply` on the admin server, or GraphQL '
            f'`askJanus` / `janusTurn` at `POST {base}/graphql/`, with a token the merchant '
            "allowed to talk to Janus. Janus works with that token's permissions.\n\n"
            '**Discovery manifests**\n'
            f'- Universal Commerce Protocol profile: `{base}/.well-known/ucp`\n'
            f'- Legacy UCP manifest (pre-spec): `{base}/.well-known/ucp.json`\n'
            f'- Trusted Agent Protocol: `{base}/.well-known/agent.json`\n\n'
            "**Auth**: any client may list a server's tools (`initialize`, `tools/list`). "
            'Calling one (`tools/call`) needs a Bearer token the merchant issued '
            '(Dashboard → Developer → API tokens) on every server, and a token reaches '
            'only the scopes it was given.'
        )
        if isinstance(value, list):
            value.append({'heading': 'Agent commerce endpoints', 'body': body, 'priority': 10})
        return value

    def contribute_storefront_blocks(self) -> list:
        # WebMCP (Chrome 149 origin trial): the storefront registers search,
        # add-to-cart and cart tools with the agent driving the visitor's
        # browser, backed by the store's own GraphQL endpoint. Renders only the
        # definitions plus a guarded script; browsers without modelContext see
        # nothing. The themes' search, add-to-cart and newsletter forms carry
        # the declarative counterpart (toolname/tooldescription, vocabulary in
        # tests/test_webmcp_forms.py). Lighthouse's "Agentic Browsing" category
        # scores the declarative half; its Chrome cannot see this script.
        from morpheus.app import StorefrontBlock

        return [
            StorefrontBlock(
                slot='global_below_body',
                template='agent_mcp/blocks/webmcp.html',
                priority=85,
            ),
        ]

    # The public storefront MCP (R14) reads these per call; a switch flipped on the
    # dashboard reaches every worker within this window.
    config_fresh_s = 10

    def get_config_schema(self) -> dict:
        # Who may call without a token, and how often, is the merchant's to decide.
        return {
            'type': 'object',
            'x-agent-writable': False,
            'properties': {
                'public_storefront_mcp': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Let AI shopping agents use the shop without a token',
                    'description': (
                        'On: an agent can search the products the shop sells and read one '
                        '(/mcp/storefront/v1/), and fill a cart (/mcp/cart/v1/), without an '
                        'API token. It sees what a shopper sees: no drafts, stock counts or '
                        'sales. Checkout and every other tool still need a token.'
                    ),
                },
                'public_mcp_calls_per_minute': {
                    'type': 'integer',
                    'default': 30,
                    'minimum': 1,
                    'maximum': 600,
                    'title': 'Calls a minute per address',
                    'description': 'For an agent the shop cannot verify, counted by its address.',
                },
                'verified_agent_calls_per_minute': {
                    'type': 'integer',
                    'default': 300,
                    'minimum': 1,
                    'maximum': 3000,
                    'title': 'Calls a minute per verified agent',
                    'description': (
                        'For an agent that proves who it is (a Cloudflare-verified bot or a '
                        'Web Bot Auth signature), counted by its name.'
                    ),
                },
            },
        }

    def contribute_settings_panel(self):
        return SettingsPanel(
            label='AI shopping agents',
            schema=self.get_config_schema(),
            category='channels',
        )

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='API tokens',
                slug='tokens',
                view='plugins.installed.agent_mcp.dashboard.tokens_view',
                icon='key-round',
                section='developer',
                order=20,
                nav='settings',
                hint='Bearer tokens for the MCP server and the API',
            ),
        ]
