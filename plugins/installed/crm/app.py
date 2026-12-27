"""CRM plugin — leads, accounts, deals, interactions, tasks, an Account Manager agent."""

from __future__ import annotations

import logging

from morpheus.app import DashboardPage, Plugin, SettingsPanel, StorefrontBlock
from morpheus.core import events

logger = logging.getLogger('morpheus.crm')


class CrmPlugin(Plugin):
    name = 'crm'
    label = 'CRM'
    version = '1.0.0'
    description = (
        'Customer relationship management: leads, accounts, deals + pipelines, '
        'interactions timeline, follow-up tasks, customer notes, and an '
        'Account Manager agent that drives the day-to-day relationship work.'
    )
    has_models = True
    requires = ['customers', 'orders', 'agent_core', 'admin_dashboard']
    # Every web worker renders the chat widget from these settings: without a window
    # each keeps what it first read until the next deploy (crm/chat_email.py).
    config_fresh_s = 30.0

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.crm import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_graphql_extension('plugins.installed.crm.graphql.queries')
        self.register_graphql_extension('plugins.installed.crm.graphql.mutations')
        self.register_urls(
            'plugins.installed.crm.urls',
            prefix='dashboard/crm/',
            namespace='crm',
        )
        # Public support-chat endpoints for the storefront widget.
        self.register_urls(
            'plugins.installed.crm.urls_storefront',
            prefix='',
            namespace='crm_support',
        )

        self.register_hook(events.CUSTOMER_REGISTERED, self.on_customer_registered, priority=70)
        self.register_hook(events.ORDER_PLACED, self.on_order_placed, priority=70)
        self.register_hook(events.CART_ABANDONED, self.on_cart_abandoned, priority=70)
        # Newsletter signups become Leads (the capture the shadowed storefront
        # view was supposed to do and never did).
        self.register_hook(events.NEWSLETTER_SUBSCRIBED, self.on_newsletter_subscribed, priority=70)
        # Contribute newsletter-signup activity to the dashboard home feed.
        self.register_hook(events.ACTIVITY_FEED, self.on_activity_feed, priority=60)
        from plugins.installed.crm.views import on_today  # noqa: PLC0415

        self.register_hook(events.DASHBOARD_TODAY, on_today, priority=30)
        from plugins.installed.crm.chat_email import on_email_delivered

        self.register_hook(events.EMAIL_DELIVERED, on_email_delivered, priority=50)
        # Contacts → Leads lists the leads that have no account.
        from plugins.installed.crm.contacts import contacts_leads  # noqa: PLC0415

        self.register_hook(events.CONTACTS_LEADS, contacts_leads, priority=50)
        self._register_beat_schedule()

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Leads (by email, name, company or phone), emails (by subject or sender) and
        chats in the dashboard's search box."""
        from urllib.parse import quote

        from plugins import dashboard_search as ds
        from plugins.installed.crm.models import (
            ChatThread,
            CrmTask,
            CustomerNote,
            Deal,
            Lead,
            MailMessage,
        )

        ds.add(
            value,
            Lead.objects.order_by('-created_at'),
            query,
            words,
            fields=('email', 'first_name', 'last_name', 'company', 'phone'),
            section='CRM',
            kind='lead',
            icon='target',
            capability='crm.read',
            label=lambda lead: f'{lead.first_name} {lead.last_name}'.strip() or lead.email,
            hint=lambda lead: ' · '.join(x for x in ('Lead', lead.company, lead.status) if x),
            url=lambda lead: f'/dashboard/crm/leads/?q={quote(lead.email or lead.last_name)}',
        )
        ds.add(
            value,
            MailMessage.objects.filter(removed_at=None).order_by('-created_at'),
            query,
            words,
            fields=('subject', 'from_address'),
            text=('body_text',),
            section='CRM',
            kind='mail',
            icon='mail',
            capability='crm.write',
            label=lambda m: m.subject or '(no subject)',
            hint=lambda m: f'Email · {m.from_address}',
            url=lambda m: f'/dashboard/crm/inbox/{m.pk}/',
        )
        ds.add(
            value,
            Deal.objects.select_related('account', 'stage').filter(closed_at=None),
            query,
            words,
            fields=('name', 'account__name'),
            section='CRM',
            kind='deal',
            icon='target',
            capability='crm.read',
            label=lambda d: d.name,
            hint=lambda d: ' · '.join(
                str(x) for x in ('Deal', d.account and d.account.name, d.stage, d.value) if x
            ),
            url=lambda d: ds.one('/dashboard/crm/pipeline/', d),
        )
        ds.add(
            value,
            CrmTask.objects.filter(completed_at=None),
            query,
            words,
            fields=('title',),
            text=('description',),
            section='CRM',
            kind='task',
            icon='check-square',
            capability='crm.read',
            label=lambda t: t.title,
            hint=lambda t: 'Task',
            url=lambda t: ds.one('/dashboard/crm/tasks/', t),
        )
        ds.add(
            value,
            CustomerNote.objects.select_related('customer'),
            query,
            words,
            fields=('customer__email',),
            text=('body',),
            section='CRM',
            kind='note',
            icon='file-text',
            capability='crm.read',
            label=lambda n: f'Note on {n.customer.email}',
            hint=lambda n: '',
            url=lambda n: f'/dashboard/customers/{n.customer_id}/',
        )
        ds.create(
            value, words, 'New email', '/dashboard/crm/inbox/compose/', capability='crm.write'
        )
        return ds.add(
            value,
            ChatThread.objects.order_by('-created_at'),
            query,
            words,
            fields=('email', 'subject'),
            text=('messages__body',),
            section='CRM',
            kind='chat',
            icon='message-circle',
            capability='crm.write',
            label=lambda t: t.subject or t.email or 'Chat',
            hint=lambda t: ' · '.join(x for x in ('Chat', t.email) if x),
            url=lambda t: f'/dashboard/crm/chat/{t.pk}/',
        )

    def _register_beat_schedule(self) -> None:
        from celery.schedules import crontab  # noqa: PLC0415
        from django.conf import settings  # noqa: PLC0415

        schedule = getattr(settings, 'CELERY_BEAT_SCHEDULE', None)
        if schedule is None:
            return
        schedule.setdefault(
            'crm.poll_mailboxes',
            {
                'task': 'crm.poll_mailboxes',
                'schedule': crontab(minute='*/5'),
            },
        )
        schedule.setdefault(
            'crm.email_unseen_chat_replies',
            {
                'task': 'crm.email_unseen_chat_replies',
                'schedule': crontab(minute='*'),
            },
        )

    # ── Hooks ─────────────────────────────────────────────────────────────────

    def on_newsletter_subscribed(self, email=None, source='newsletter', **kwargs):
        """NEWSLETTER_SUBSCRIBED → CRM Lead (idempotent, fail-soft)."""
        if not email:
            return
        try:
            from plugins.installed.crm.services import upsert_lead

            upsert_lead(email=email, source='newsletter', metadata={'signup_source': source})
        except Exception as exc:  # noqa: BLE001 — lead capture must never break signup
            import logging

            logging.getLogger('morpheus.crm').warning(
                'newsletter lead capture failed for %s: %s', email, exc, exc_info=True
            )

    def on_activity_feed(self, value, limit=20, **kwargs):
        """Fold recent newsletter signups into the dashboard home feed
        (``ACTIVITY_FEED`` filter). Append own items, return the list.
        """
        from plugins.installed.crm.models import Lead  # noqa: PLC0415

        for lead in Lead.objects.filter(source='newsletter').order_by('-created_at')[:limit]:
            value.append(
                {
                    'kind': 'newsletter',
                    'capability': 'crm.read',
                    'icon': 'mail',
                    'label': f'Newsletter signup: {lead.email}',
                    'hint': '',
                    # There is no page per lead; the leads list is the one that exists.
                    'url': '/dashboard/crm/leads/',
                    'when': lead.created_at,
                }
            )
        return value

    def on_customer_registered(self, customer, **kwargs):
        """If a lead exists for this email, mark it converted; otherwise create one."""
        if not self.get_config_value('auto_create_lead_on_register', True):
            return
        try:
            from plugins.installed.crm.models import Lead  # noqa: PLC0415
            from plugins.installed.crm.services import (  # noqa: PLC0415
                convert_lead,
                log_interaction,
                upsert_lead,
            )

            email = (getattr(customer, 'email', '') or '').strip().lower()
            if not email:
                return
            existing = Lead.objects.filter(email__iexact=email).first()
            if existing is None:
                existing = upsert_lead(
                    email=email,
                    first_name=getattr(customer, 'first_name', '') or '',
                    last_name=getattr(customer, 'last_name', '') or '',
                    source='storefront',
                )
            convert_lead(lead=existing, customer=customer)
            log_interaction(
                subject=customer,
                kind='system',
                direction='internal',
                summary='Customer registered',
                actor_name='system',
            )
        except Exception as e:  # noqa: BLE001 — never block registration
            logger.warning('crm: customer_registered hook failed: %s', e, exc_info=True)

    def on_order_placed(self, order, **kwargs):
        """Append an order activity row to the customer's timeline."""
        try:
            from plugins.installed.crm.services import log_interaction  # noqa: PLC0415

            customer = getattr(order, 'customer', None)
            if customer is None:
                return
            log_interaction(
                subject=customer,
                kind='order',
                direction='inbound',
                summary=f'Placed order #{order.order_number} for {order.total}',
                actor_name='system',
                metadata={
                    'order_id': str(order.id),
                    'order_number': order.order_number,
                    'total': str(getattr(order.total, 'amount', '')),
                    'currency': str(getattr(order.total, 'currency', '')),
                },
            )
        except Exception as e:  # noqa: BLE001
            logger.warning('crm: order_placed hook failed: %s', e, exc_info=True)

    def on_cart_abandoned(self, cart, **kwargs):
        """Create a 24-hour follow-up task on the customer (if there is one)."""
        if not self.get_config_value('auto_followup_on_abandoned_cart', True):
            return
        try:
            from plugins.installed.crm.services import create_followup_task  # noqa: PLC0415

            customer = getattr(cart, 'customer', None)
            if customer is None:
                return
            create_followup_task(
                subject=customer,
                title=f'Cart recovery: {customer.email or "customer"}',
                description=f'Cart {cart.id} abandoned. Suggest a personal note or discount.',
                due_in_hours=24,
                priority='normal',
            )
        except Exception as e:  # noqa: BLE001
            logger.warning('crm: cart_abandoned hook failed: %s', e, exc_info=True)

    # ── Contribution surfaces ─────────────────────────────────────────────────

    def contribute_agent_tools(self) -> list:
        from plugins.installed.crm.agent_tools import (  # noqa: PLC0415
            advance_deal_tool,
            create_lead_tool,
            crm_reply_support_tool,
            crm_support_threads_tool,
            customer_timeline_tool,
            find_leads_tool,
            list_open_tasks_tool,
            log_interaction_tool,
        )

        return [
            find_leads_tool,
            create_lead_tool,
            log_interaction_tool,
            list_open_tasks_tool,
            advance_deal_tool,
            customer_timeline_tool,
            crm_support_threads_tool,
            crm_reply_support_tool,
        ]

    def contribute_skills(self) -> list:
        """The CRM skill — opt in via skills=['crm'] for sales-pipeline work.

        Once the account_manager specialist is collapsed (planned), this is
        the durable home of its prompt — same capabilities, runtime composition.
        """
        from core.agents import Skill  # noqa: PLC0415
        from plugins.installed.crm.agent_tools import (  # noqa: PLC0415
            advance_deal_tool,
            create_lead_tool,
            customer_timeline_tool,
            find_leads_tool,
            list_open_tasks_tool,
            log_interaction_tool,
        )

        return [
            Skill(
                name='crm',
                label='CRM Pipeline',
                description='Lead management, deal pipeline, customer timeline.',
                tools=(
                    find_leads_tool,
                    create_lead_tool,
                    log_interaction_tool,
                    list_open_tasks_tool,
                    advance_deal_tool,
                    customer_timeline_tool,
                ),
                system_prompt_prelude=(
                    'You are working on CRM / sales-pipeline tasks. Always:\n'
                    '  • Search for an existing lead before creating a new one — '
                    'duplicates pollute the pipeline.\n'
                    '  • Confirm before advancing a deal stage; that change is '
                    'visible to the whole team.\n'
                    '  • When logging an interaction, include the channel '
                    '(email/call/meeting) and a one-line outcome.'
                ),
            )
        ]

    def contribute_agents(self) -> list:
        from plugins.installed.crm.agents import AccountManagerAgent  # noqa: PLC0415

        return [AccountManagerAgent()]

    def contribute_dashboard_pages(self) -> list:
        # Leads live here and, without an account, under Contacts → Leads too
        # (CONTACTS_LEADS). They never become Customer rows: an account made
        # for a newsletter address would block that person's own sign-up.
        return [
            DashboardPage(
                label='Overview',
                slug='home',
                view='plugins.installed.crm.views.crm_home',
                icon='users-round',
                section='crm',
                order=30,
            ),
            DashboardPage(
                label='Leads',
                slug='leads',
                view='plugins.installed.crm.views.leads_list',
                icon='user-plus',
                section='crm',
                order=31,
                url='/dashboard/crm/leads/',
            ),
            DashboardPage(
                label='Inbox',
                slug='inbox',
                view='plugins.installed.crm.views.inbox_list',
                icon='inbox',
                section='crm',
                order=32,
            ),
            DashboardPage(
                label='Support chat',
                slug='chat',
                view='plugins.installed.crm.chat_views.chat_inbox',
                icon='message-circle',
                section='crm',
                order=33,
                url='/dashboard/crm/chat/',
            ),
            DashboardPage(
                label='Pipeline',
                slug='pipeline',
                view='plugins.installed.crm.views.pipeline_board',
                icon='kanban',
                section='crm',
                order=34,
            ),
            DashboardPage(
                label='Tasks',
                slug='tasks',
                view='plugins.installed.crm.views.tasks_list',
                icon='list-checks',
                section='crm',
                order=35,
            ),
        ]

    def contribute_storefront_blocks(self) -> list:
        # Customer-facing support-chat bubble (replaces the old agent_core
        # "concierge" widget). Disable CRM and the chat disappears.
        return [
            StorefrontBlock(
                slot='global_below_body',
                template='crm/blocks/support_chat.html',
                priority=80,
            ),
        ]

    def contribute_email_templates(self) -> list:
        from morpheus.app import EmailTemplateDef

        return [
            EmailTemplateDef(
                key='crm_support_new_message',
                label='Support chat — new message',
                default_subject='New support message',
                group='CRM',
                description='Sent to staff when a customer needs a reply in support chat.',
            ),
            EmailTemplateDef(
                key='crm_chat_reply',
                label='Support chat — reply the shopper has not seen',
                default_subject='A reply to your message',
                group='CRM',
                description=(
                    'Sent to a shopper when a reply in support chat waits unseen and no mailbox '
                    'is connected (with one, the reply comes from the mailbox).'
                ),
            ),
        ]

    def contribute_settings_panel(self) -> SettingsPanel:
        return SettingsPanel(
            label='CRM',
            description='Lead capture, follow-up automation, B2B accounts.',
            schema=self.get_config_schema(),
            category='marketing',
        )

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'auto_create_lead_on_register': {
                    'type': 'boolean',
                    'default': True,
                    'title': 'Auto-create lead when a customer registers',
                },
                'auto_followup_on_abandoned_cart': {
                    'type': 'boolean',
                    'default': True,
                    'title': 'Auto-create follow-up task on abandoned cart',
                },
                'chat_require_email': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Support chat asks for an email before the first message',
                    'description': 'A signed-in shopper is never asked: their account email is used.',
                },
                'chat_email_replies_after_minutes': {
                    'type': 'integer',
                    'default': 0,
                    'minimum': 0,
                    'maximum': 1380,
                    'title': 'Email a chat reply the shopper has not seen after (minutes)',
                    'description': (
                        '0 = never. With a connected mailbox the email comes from it, and the '
                        "shopper's reply by email comes back into the chat."
                    ),
                },
            },
        }
