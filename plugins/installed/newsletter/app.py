"""Newsletter plugin — subscriber list (double opt-in) + signup popups, under
Marketing. Sending reuses marketing.EmailCampaign (Phase 3). See
docs/plans/newsletter.md.
"""

from __future__ import annotations

from morpheus.app import (
    DashboardCard,
    DashboardPage,
    EmailTemplateDef,
    Plugin,
    SettingsPanel,
    StorefrontBlock,
)
from morpheus.core import events


class NewsletterPlugin(Plugin):
    name = 'newsletter'
    label = 'Newsletter'
    version = '0.1.0'
    description = (
        'Email capture (signup popups) + a double-opt-in subscriber list. '
        'Sends reuse the marketing email-campaign engine.'
    )
    has_models = True
    requires = ['marketing']

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.newsletter import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_hook(events.DASHBOARD_CREATE, self.on_dashboard_create)
        # Public capture + one-click confirm/unsubscribe endpoints.
        self.register_urls('plugins.installed.newsletter.urls', prefix='', namespace='newsletter')
        # Merchant dashboard (subscribers + popups + campaign sending), under Marketing.
        self.register_urls(
            'plugins.installed.newsletter.urls_dashboard',
            prefix='dashboard/newsletter/',
            namespace='newsletter_dashboard',
        )
        # Win-back: the nightly RFM rescore fires this on segment flips; we act
        # on the drop to at-risk (consent-gated + deduped inside send_winback).
        self.register_hook(events.CUSTOMER_SEGMENT_CHANGED, self.on_segment_changed, priority=50)
        # The opt-in tick at checkout, and the subscription a ticked order starts.
        from plugins.installed.newsletter import checkout  # noqa: PLC0415

        self.register_hook(events.CHECKOUT_FIELDS, checkout.on_checkout_fields, priority=50)
        self.register_hook(events.ORDER_PLACED, checkout.on_order_placed, priority=60)
        # A marketing email outside a campaign (workflows) asks us whether the
        # address opted in, and gets its unsubscribe link and headers back.
        self.register_hook(
            events.MARKETING_EMAIL_RECIPIENT, self.on_marketing_email_recipient, priority=50
        )
        # Scheduled campaigns go out at their time (registered name, not the path).
        self.register_celery_beat(
            'newsletter:send_due_campaigns',
            {'task': 'newsletter.send_due_campaigns', 'schedule': 300},
        )

    def on_dashboard_create(self, value, **kwargs):
        """The top bar's New menu (DASHBOARD_CREATE)."""
        value.append(
            {
                'label': 'Email campaign',
                'url': '/dashboard/newsletter/campaigns/new/',
                'icon': 'mail',
                'order': 40,
                'capability': 'marketing.write',
            }
        )
        return value

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Sign-up popups (by name or headline) in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.marketing.models import EmailCampaign
        from plugins.installed.newsletter.models import NewsletterSubscriber, SignupPopup

        ds.add(
            value,
            NewsletterSubscriber,
            query,
            words,
            fields=('email',),
            section='Newsletter',
            kind='subscriber',
            icon='mail',
            capability='marketing.read',
            label=lambda s: s.email,
            hint=lambda s: f'Subscriber · {s.status}',
            url=lambda s: ds.one('/dashboard/newsletter/', s),
        )
        ds.add(
            value,
            EmailCampaign.objects.order_by('-created_at'),
            query,
            words,
            fields=('name', 'subject'),
            text=('html_body', 'text_body'),
            section='Newsletter',
            kind='campaign',
            icon='send',
            capability='marketing.read',
            label=lambda c: c.name,
            hint=lambda c: f'Campaign · {c.status}',
            url=lambda c: f'/dashboard/newsletter/campaigns/{c.pk}/',
        )
        ds.create(
            value,
            words,
            'New campaign',
            '/dashboard/newsletter/campaigns/new/',
            capability='marketing.write',
        )
        return ds.add(
            value,
            SignupPopup,
            query,
            words,
            fields=('name', 'headline'),
            section='Newsletter',
            kind='popup',
            icon='megaphone',
            capability='marketing.write',
            label=lambda p: p.name,
            hint=lambda p: f'Sign-up popup · {p.headline}',
            url=lambda p: f'/dashboard/newsletter/popups/{p.pk}/',
        )

    def on_marketing_email_recipient(self, value, email='', **kwargs):
        """The unsubscribe link and RFC 8058 headers for a confirmed subscriber."""
        from plugins.installed.newsletter.models import NewsletterSubscriber
        from plugins.installed.newsletter.services import _unsubscribe_url
        from plugins.installed.newsletter.tasks import _unsubscribe_headers

        address = (email or '').strip()
        sub = (
            NewsletterSubscriber.objects.filter(email__iexact=address, status='confirmed').first()
            if address
            else None
        )
        if sub is None:
            return value
        return {
            'headers': _unsubscribe_headers(sub.confirm_token),
            'unsubscribe_url': _unsubscribe_url(sub.confirm_token),
        }

    def on_segment_changed(self, customer=None, new=None, **kwargs):
        """Queue a win-back email when a customer slips to at-risk.

        Fail-soft — a marketing side-effect must never break the rescore task.
        All the guards (consent, dedupe window, config toggle) live in
        ``tasks.send_winback``.
        """
        if customer is None or new != 'at_risk':
            return
        try:
            if not self.get_config_value('winback_enabled', True):
                return
            from plugins.installed.newsletter.tasks import send_winback

            send_winback(customer)
        except Exception as exc:  # noqa: BLE001
            import logging

            logging.getLogger('morpheus.newsletter').warning(
                'winback for %s failed: %s', getattr(customer, 'pk', '?'), exc, exc_info=True
            )

    def contribute_dashboard_cards(self) -> list:
        # A card on the Marketing landing, beside other apps' cards.
        return [
            DashboardCard(
                section='marketing',
                title='Newsletter',
                data='plugins.installed.newsletter.cards.newsletter_card',
                url='/dashboard/newsletter/',
                cta='Open subscribers',
                icon='mail',
                order=40,
                capability='marketing.read',
            )
        ]

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Subscribers',
                slug='subscribers',
                view='plugins.installed.newsletter.dashboard.subscribers_view',
                icon='mail',
                section='marketing',
                order=40,
                url='/dashboard/newsletter/',
                group='Newsletter',
            ),
            DashboardPage(
                label='Popups',
                slug='popups',
                view='plugins.installed.newsletter.dashboard.popups_view',
                icon='message-square',
                section='marketing',
                order=42,
                nav='main',
                url='/dashboard/newsletter/popups/',
                group='Newsletter',
            ),
            DashboardPage(
                label='Campaigns',
                slug='newsletter-campaigns',
                view='plugins.installed.newsletter.dashboard.campaigns_view',
                icon='send',
                section='marketing',
                order=41,
                url='/dashboard/newsletter/campaigns/',
                group='Newsletter',
            ),
        ]

    def contribute_storefront_blocks(self) -> list:
        # Renders the active signup popup (with JS triggers) on every page.
        # The template no-ops when no popup is enabled.
        return [
            StorefrontBlock(
                slot='global_below_body',
                template='newsletter/blocks/signup_popup.html',
                priority=70,
            ),
        ]

    def contribute_agent_tools(self) -> list:
        from plugins.installed.newsletter.agent_tools import (
            newsletter_campaign_cancel_tool,
            newsletter_campaign_create_tool,
            newsletter_campaign_send_tool,
            newsletter_campaigns_tool,
            newsletter_create_popup_tool,
            newsletter_list_subscribers_tool,
            newsletter_stats_tool,
            newsletter_toggle_popup_tool,
        )

        return [
            newsletter_stats_tool,
            newsletter_list_subscribers_tool,
            newsletter_create_popup_tool,
            newsletter_toggle_popup_tool,
            newsletter_campaigns_tool,
            newsletter_campaign_create_tool,
            newsletter_campaign_send_tool,
            newsletter_campaign_cancel_tool,
        ]

    def contribute_email_templates(self) -> list:
        return [
            EmailTemplateDef(
                key='newsletter_confirm',
                label='Newsletter — confirm subscription',
                default_subject='Please confirm your subscription',
                group='Newsletter',
                description='Double opt-in confirmation sent when someone subscribes.',
            ),
            EmailTemplateDef(
                key='newsletter_welcome',
                label='Newsletter — welcome',
                default_subject='You’re subscribed 🎉',
                group='Newsletter',
                description='Sent once a subscriber confirms their email.',
            ),
            EmailTemplateDef(
                key='newsletter_winback',
                label='Newsletter — win-back',
                default_subject='We saved some books for you',
                group='Newsletter',
                description=(
                    'Sent (at most once a month) when a subscribed customer '
                    'slips into the at-risk RFM segment.'
                ),
            ),
        ]

    def contribute_settings_panel(self):
        return SettingsPanel(
            label='Newsletter',
            description='Sign-up at checkout, and win-back emails for lapsed subscribers.',
            schema=self.get_config_schema(),
            category='marketing',
        )

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'checkout_opt_in': {
                    'type': 'boolean',
                    'title': 'Ask for newsletter sign-up at checkout',
                    'description': (
                        'An unticked box at checkout: "Email me news and offers". A '
                        'shopper who ticks it gets the confirmation email, and joins the '
                        'list once they confirm.'
                    ),
                    'default': False,
                },
                'winback_enabled': {
                    'type': 'boolean',
                    'title': 'Send win-back emails',
                    'description': (
                        'Email confirmed subscribers when they slip into the '
                        'at-risk segment (max one per address per 30 days).'
                    ),
                    'default': True,
                },
                'winback_coupon_code': {
                    'type': 'string',
                    'title': 'Win-back coupon code',
                    'description': (
                        'Optional existing coupon code to include in the '
                        'win-back email. Leave blank for none.'
                    ),
                    'default': '',
                },
            },
        }
