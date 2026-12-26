"""
agent_core — the platform agent layer plugin.

Wires the kernel `core.agents` module into Django: persistent runs, GraphQL,
streaming chat endpoint, dashboard, and four built-in agents.

Other plugins extend the agent layer through:

    class FooPlugin(Plugin):
        def contribute_agent_tools(self):
            return [my_tool]
        def contribute_agents(self):
            return [MyAgent()]

…which `agent_core` does not need to know about — the registry collects
contributions from every active plugin.
"""

from __future__ import annotations

import logging

from morpheus.app import DashboardPage, Plugin, SettingsPanel
from morpheus.core import events

logger = logging.getLogger('morpheus.agent_core')

# Merchant-facing agent guardrails. Enforced in core (core/agents/guardrails.py
# reads these keys): the kill switch + daily caps gate both agent runtimes, and
# the price/refund caps gate the catalog/orders money tools. The compliance
# report (compliance.py:_guardrail_config) reads the SAME keys — keep the two in
# sync (there is no shared constant; they are coupled by string match).
# They are the merchant's limits on agents, so no agent changes them
# (`x-agent-writable`, v0.173.0).
_GUARDRAIL_PROPS = {
    'agents_paused': {
        'x-agent-writable': False,
        'type': 'boolean',
        'default': False,
        'title': 'Pause all agents (kill switch)',
        'description': (
            'When on, every agent run is refused and Linda declines gracefully. '
            'Flip off to resume — it takes effect on the next run/turn.'
        ),
    },
    'max_agent_runs_daily': {
        'x-agent-writable': False,
        'type': 'integer',
        'minimum': 0,
        'default': 0,
        'title': 'Max agent runs per day',
        'description': (
            '0 = unlimited. A hard daily ceiling on autonomous agent runs — the '
            'model-independent circuit breaker (fires even on unpriced models).'
        ),
    },
    'spend_cap_daily': {
        'x-agent-writable': False,
        'type': 'number',
        'minimum': 0,
        'default': 0,
        'title': 'Max estimated agent spend per day (USD)',
        'description': (
            '0 = off. Best-effort ceiling using estimated model pricing; it does '
            'NOT bound models with no known price (self-hosted / unpriced) — use '
            'the run cap above for a hard limit.'
        ),
    },
    'max_price_change_pct': {
        'x-agent-writable': False,
        'type': 'number',
        'minimum': 0,
        'default': 0,
        'title': 'Max price change per action (%)',
        'description': '0 = no cap. An agent price edit larger than this (up or down) is refused.',
    },
    'max_refund_value': {
        'x-agent-writable': False,
        'type': 'number',
        'minimum': 0,
        'default': 0,
        'title': 'Max refund per action (store currency)',
        'description': '0 = no cap. An agent refund above this amount is refused.',
    },
}


class AgentCorePlugin(Plugin):
    # Internal name kept stable — referenced in PluginConfig rows,
    # migrations, scoped permissions. User-facing label + description
    # describe what this plugin actually contributes to Morpheus.
    name = 'agent_core'
    label = 'Linda agent tools + sub-agents'
    version = '1.0.0'
    description = (
        'Tool catalogue Linda calls on — catalog reads + writes, order ops, '
        'inventory, content drafting, analytics. Also: the kernel runtime '
        'shared by sub-agents (Concierge, Merchant Ops, Pricing, Content '
        'Writer). Linda herself lives in core.assistant (not a plugin); '
        'this layer provides her capabilities.'
    )
    has_models = True
    # Never listed in the Apps catalogue: the merchant meets this app as
    # "Linda", through core/assistant/, and never installed it by name.
    # (Was a hardcoded SYSTEM_PLUGINS set inside admin_dashboard.)
    system = True
    requires = ['catalog', 'orders']

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.agent_core import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

        self.register_graphql_extension('plugins.installed.agent_core.graphql.queries')
        self.register_graphql_extension('plugins.installed.agent_core.graphql.mutations')
        self.register_urls(
            'plugins.installed.agent_core.urls_api',
            prefix='api/',
            namespace='agent_core_api',
        )
        self.register_urls(
            'plugins.installed.agent_core.urls_dashboard',
            prefix='dashboard/agents/',
            namespace='agent_core_dash',
        )
        # Contribute recent agent runs to the dashboard home feed, and the
        # run-count half of the home page's ai_summary box.
        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_hook(events.ACTIVITY_FEED, self.on_activity_feed, priority=30)
        self.register_hook(events.DASHBOARD_HOME_PANELS, self.on_dashboard_panels, priority=40)
        self._register_beat_schedule()

    def on_dashboard_search(self, value, query='', words=None, user=None, **kwargs):
        """The person's own Linda chats (by title or what was said), automations and
        reports in the dashboard's search box."""
        from core.assistant.models import AssistantConversation, CodeProposal
        from plugins import dashboard_search as ds
        from plugins.installed.agent_core.models import BackgroundAgent

        if user is not None:
            ds.add(
                value,
                AssistantConversation.objects.filter(user=user).order_by('-updated_at'),
                query,
                words,
                fields=('title',),
                text=('messages__content',),
                section='Linda',
                kind='chat',
                icon='sparkles',
                label=lambda c: c.title or 'Chat',
                hint=lambda c: 'Your chat',
                url=lambda c: f'/dashboard/assistant/?c={c.pk}',
            )
        ds.add(
            value,
            BackgroundAgent,
            query,
            words,
            fields=('name',),
            text=('prompt',),
            section='Linda',
            kind='automation',
            icon='clock',
            capability='system.write',
            label=lambda b: b.name,
            hint=lambda b: f'Automation · {b.state}',
            url=lambda b: ds.one('/dashboard/agents/background/', b),
        )
        return ds.add(
            value,
            CodeProposal,
            query,
            words,
            fields=('title', 'area'),
            text=('problem', 'fix'),
            section='Linda',
            kind='report',
            icon='file-text',
            capability='system.read',
            label=lambda r: r.title,
            hint=lambda r: f'Report · {r.status}',
            url=lambda r: ds.one('/dashboard/agents/reports/', r),
        )

    def on_dashboard_panels(self, value, date_range=None, **kwargs):
        """Fold active-agent and recent-run counts into ai_summary."""
        from datetime import timedelta  # noqa: PLC0415

        from django.utils import timezone  # noqa: PLC0415

        from morpheus.core import agent_registry  # noqa: PLC0415
        from plugins.installed.agent_core.models import AgentRun  # noqa: PLC0415

        summary = value.setdefault(
            'ai_summary',
            {
                'agent_count': 0,
                'recent_runs': 0,
                'unread_insights': 0,
                'provider': '',
                'has_keys': False,
            },
        )
        # The old dashboard code imported a nonexistent Agent model and the
        # fail-soft block hid it — this count was silently 0 forever. The
        # registered runtime agents are the real population.
        summary['agent_count'] = len(agent_registry.all_agents())
        summary['recent_runs'] = AgentRun.objects.filter(
            started_at__gte=timezone.now() - timedelta(days=7),
        ).count()
        return value

    def on_activity_feed(self, value, limit=20, **kwargs):
        """Fold recent agent runs into the dashboard home feed
        (``ACTIVITY_FEED`` filter). Append own items, return the list.
        """
        from plugins.installed.agent_core.models import AgentRun  # noqa: PLC0415

        for run in AgentRun.objects.order_by('-started_at')[:limit]:
            label = f'Agent: {run.agent_name}'
            if run.state == 'failed':
                label += ' — failed'
            elif run.state == 'awaiting_approval':
                label += ' — needs approval'
            value.append(
                {
                    'kind': 'agent',
                    'icon': 'bot',
                    'label': label,
                    'hint': (run.user_message or '')[:80],
                    'url': f'/dashboard/agents/{run.id}/',
                    'when': run.started_at,
                }
            )
        return value

    def _register_beat_schedule(self) -> None:
        from celery.schedules import crontab  # noqa: PLC0415
        from django.conf import settings  # noqa: PLC0415

        schedule = getattr(settings, 'CELERY_BEAT_SCHEDULE', None)
        if schedule is None:
            return
        schedule.setdefault(
            'agent_core.background_agents_tick',
            {
                'task': 'plugins.installed.agent_core.tasks.background_agents_tick',
                'schedule': crontab(minute='*'),
            },
        )
        # Stuck-run reaper — fails AgentRuns left 'running'/'queued' by a worker
        # that died (deploy / OOM / hard time-limit) with no in-process cleanup.
        schedule.setdefault(
            'agent_core.sweep_stuck_runs',
            {
                'task': 'plugins.installed.agent_core.tasks.sweep_stuck_runs',
                'schedule': crontab(minute='*/5'),
            },
        )
        # Daily merchant digest — 07:00 UTC, single MerchantInsight row.
        schedule.setdefault(
            'agent_core.generate_daily_digest',
            {
                'task': 'plugins.installed.agent_core.tasks.generate_daily_digest',
                'schedule': crontab(hour=7, minute=0),
            },
        )
        # Assistant memory decay — 04:00 UTC, drops near-zero relevance rows.
        schedule.setdefault(
            'core_assistant.decay_assistant_memories',
            {
                'task': 'core.assistant.tasks.decay_assistant_memories',
                'schedule': crontab(hour=4, minute=0),
            },
        )

    # ── Contribution surfaces ─────────────────────────────────────────────────

    def contribute_agent_tools(self) -> list:
        from plugins.installed.agent_core.tools import all_builtin_tools  # noqa: PLC0415

        return all_builtin_tools()

    def contribute_agents(self) -> list:
        from plugins.installed.agent_core.agents import all_builtin_agents  # noqa: PLC0415

        return all_builtin_agents()

    def contribute_storefront_blocks(self) -> list:
        # The storefront "concierge" widget was retired in favour of the CRM
        # support-chat widget (a real customer↔staff inbox). No storefront
        # block contributed here any more.
        return []

    def contribute_dashboard_pages(self) -> list:
        # Tabs of the Linda section (section='ai'), between the shell's own
        # Chat, Insights and Proposals tabs (admin_dashboard/navigation.py).
        # The apps catalogue hides agent_core entirely — it is a
        # SYSTEM_PLUGIN, see admin_dashboard.views_split.apps.
        # Linda-aligned labels (2026-05-23). The legacy "Ops console"
        # DashboardPage entry was removed — Linda's Chat is the ops
        # console now since every objective routes through
        # delegate.spawn_workers anyway. The merchant_ops_chat_view +
        # /dashboard/agents/console/ URL still resolve for back-compat;
        # they just aren't surfaced in the sidebar or apps catalog.
        return [
            DashboardPage(
                label='Activity',
                slug='runs',
                view='plugins.installed.agent_core.views.runs_dashboard_view',
                icon='activity',
                section='ai',
                order=80,
                group='Oversight',
                nav='main',
                url='/dashboard/agents/',
            ),
            DashboardPage(
                label='Automations',
                slug='background',
                view='plugins.installed.agent_core.views.background_agents_view',
                icon='clock',
                section='ai',
                order=30,
                nav='main',
                url='/dashboard/agents/background/',
            ),
            DashboardPage(
                label='Observability',
                slug='observability',
                view='plugins.installed.agent_core.views.observability_view',
                icon='gauge',
                section='ai',
                order=82,
                group='Oversight',
                nav='main',
                url='/dashboard/agents/observability/',
            ),
            # EU AI Act evidence export — the trail of automated AI decisions
            # (art. 12/13) + human approvals. Surfaced (nav='main') so the owner
            # can find + export it; agent_core is PROTECTED so it can't vanish.
            DashboardPage(
                label='AI Act evidence',
                slug='compliance',
                view='plugins.installed.agent_core.compliance_views.ai_act_report_view',
                icon='file-check',
                section='ai',
                order=84,
                group='Oversight',
                nav='main',
                url='/dashboard/apps/agent_core/compliance/',
            ),
            # Linda memory editor: the owner curates the cross-session facts
            # Linda reads at the top of every turn. Read = staff; edits =
            # superuser (they shape Linda's behaviour).
            DashboardPage(
                label='Memory',
                slug='memory',
                view='plugins.installed.agent_core.views.memory_list_view',
                icon='brain',
                section='ai',
                order=50,
                nav='main',
                url='/dashboard/agents/memory/',
            ),
            # Defects Janus found in Morpheus's own code, for the owner to review
            # and send to the Morpheus project (core/assistant/reports.py).
            DashboardPage(
                label='Reports',
                slug='reports',
                view='plugins.installed.agent_core.views.reports_list_view',
                icon='message-square-warning',
                section='ai',
                order=55,
                nav='main',
                url='/dashboard/agents/reports/',
            ),
        ]

    def contribute_settings_panel(self) -> SettingsPanel:
        # Agent guardrails — the merchant's hard limits on autonomous agent
        # behaviour. agent_core is a PROTECTED plugin, so this compliance-adjacent
        # surface can't be disabled. Enforced in core/agents/guardrails.py.
        return SettingsPanel(
            label='Agent guardrails',
            category='ai',
            description=(
                'Hard limits on what Linda and the agents can do on their own — a '
                'kill switch, daily run/spend caps, and per-action price and refund '
                'ceilings.'
            ),
            schema={'type': 'object', 'properties': dict(_GUARDRAIL_PROPS)},
        )

    def get_config_schema(self) -> dict:
        # The guardrail keys live here too (not just in the panel) so
        # get_config_value resolves their defaults before a store ever saves the
        # panel. merchant_ops_enabled is an internal flag — kept out of the panel,
        # present here for its default.
        return {
            'type': 'object',
            'properties': {
                # Storefront concierge widget retired → CRM support chat owns
                # the customer-facing chat surface now.
                'merchant_ops_enabled': {
                    'type': 'boolean',
                    'default': True,
                    'title': 'Enable Merchant Ops console',
                },
                **_GUARDRAIL_PROPS,
            },
        }
