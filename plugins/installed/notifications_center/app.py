"""notifications_center plugin manifest."""

from __future__ import annotations

import logging

from morpheus.app import DashboardPage, Plugin, SettingsPanel
from morpheus.core import MorpheusEvents

logger = logging.getLogger('morpheus.notifications_center')


class NotificationsCenterPlugin(Plugin):
    name = 'notifications_center'
    label = 'Notifications center'
    version = '0.2.0'
    description = (
        'Persistent staff inbox for events that need follow-up: orders, returns, '
        'low stock, and payments, refunds, labels, emails or backups that failed. '
        'Repeats stack, each notification has a level, staff snooze, archive and '
        'mute kinds. A daily summary goes out by email when switched on.'
    )
    has_models = True
    # The worker reads the summary's settings, which a web process saves.
    config_fresh_s = 30.0

    def ready(self) -> None:
        self.register_hook(MorpheusEvents.DASHBOARD_SEARCH, self.on_dashboard_search)
        self.register_urls(
            'plugins.installed.notifications_center.urls',
            prefix='dashboard/notifications/',
            namespace='notifications_center',
        )
        # Subscribe to platform events that staff care about. RMA-created
        # already wires direct in orders.refunds; the rest funnel through
        # generic hook listeners here so the notifications plugin owns
        # all the fan-out shaping in one place.
        try:
            from morpheus.core import events

            self.register_hook(events.ORDER_RECEIVED, self._on_order_received, priority=80)
            self.register_hook(events.PRODUCT_LOW_STOCK, self._on_low_stock, priority=80)
            self.register_hook(events.PRODUCT_OUT_OF_STOCK, self._on_out_of_stock, priority=80)
        except Exception as e:  # noqa: BLE001
            logger.debug('notifications_center: inventory events unavailable: %s', e)
        self.register_hook(MorpheusEvents.STAFF_ALERT, self._on_staff_alert, priority=80)
        self.register_hook(MorpheusEvents.PAYMENT_FAILED, self._on_payment_failed, priority=80)
        self.register_celery_beat(
            'notifications_center:daily_summary',
            {'task': 'notifications_center.send_daily_summary', 'schedule': 15 * 60},
        )
        try:
            from core.agents.events import AgentEvents

            self.register_hook(AgentEvents.RUN_FAILED, self._on_agent_failed, priority=80)
        except Exception as e:  # noqa: BLE001
            logger.debug('notifications_center: agent events unavailable: %s', e)
        # The shell renders the bell's frame; everything else this app adds to
        # every dashboard page arrives through these seams and leaves with it.

        self.register_hook(MorpheusEvents.DASHBOARD_USER_MENU, self.on_user_menu)
        self.register_hook(MorpheusEvents.DASHBOARD_BODY_END, self.on_body_end)

    def on_dashboard_search(self, value, query='', words=None, user=None, **kwargs):
        """The person's own notifications in the dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.notifications_center.models import Notification

        if user is None:
            return value
        return ds.add(
            value,
            Notification.objects.filter(user=user).order_by('-created_at'),
            query,
            words,
            fields=('title',),
            text=('body',),
            section='Notifications',
            kind='notification',
            icon='bell',
            label=lambda n: n.title,
            hint=lambda n: '',
            url=lambda n: ds.one('/dashboard/apps/notifications_center/all/', n),
        )

    def on_user_menu(self, value, **kwargs):
        value.append(
            {
                'label': 'Notification settings',
                'url': '/dashboard/notifications/preferences/',
                'icon': 'sliders-horizontal',
                'order': 40,
            }
        )
        return value

    def on_body_end(self, value, **kwargs):
        # The bell's styles and script (static/notifications_center/bell.*).
        value.append('notifications_center/_bell_assets.html')
        return value

    # The bus runs each handler on its own and logs one that fails, and
    # notify_all_staff never raises: nothing here swallows an error unseen.

    @staticmethod
    def _on_staff_alert(kind='', title='', body='', url='', subject='', **kwargs):
        """STAFF_ALERT: an app says something failed (core/staff_alerts.py)."""
        from plugins.installed.notifications_center.services import notify_all_staff

        notify_all_staff(
            kind=kind,
            title=title,
            body=body,
            action_url=url,
            icon='alert-triangle',
            subject=subject,
        )

    @staticmethod
    def _on_payment_failed(order=None, **kwargs):
        """A declined card. All of them share one stack: a run of declines is one thing
        to look at, and the count says how many."""
        if order is None:
            return
        from plugins.installed.notifications_center.services import notify_all_staff

        notify_all_staff(
            kind='payments.declined',
            title=f'Payment declined: order #{order.order_number}',
            body=f'{order.total} from {order.email} was not paid. The reason is on the order.',
            action_url=f'/dashboard/orders/{order.order_number}/',
            icon='credit-card',
            subject='card',
        )

    @staticmethod
    def _on_order_received(order=None, **kwargs):
        if order is None:
            return
        from plugins.installed.notifications_center.services import notify_all_staff

        notify_all_staff(
            kind='orders.new',
            title=f'New order #{order.order_number}',
            body=f'{order.total} from {order.email}',
            action_url=f'/dashboard/orders/{order.order_number}/',
            icon='shopping-bag',
        )

    @staticmethod
    def _stock_alert(stock_level, kind: str, title: str, body: str, icon: str) -> None:
        from plugins.installed.notifications_center.services import notify_all_staff

        variant = getattr(stock_level, 'variant', None)
        product = getattr(variant, 'product', None) if variant else None
        name = getattr(product, 'name', '') or getattr(variant, 'sku', '') or 'item'
        notify_all_staff(
            kind=kind,
            title=f'{title}: {name}',
            body=body,
            # The product itself: its Stock card is where the count is changed.
            action_url=f'/dashboard/products/{product.pk}/'
            if product is not None
            else '/dashboard/products/',
            icon=icon,
            subject=f'variant:{getattr(variant, "pk", "") or name}',
        )

    @staticmethod
    def _on_low_stock(stock_level=None, **kwargs):
        if stock_level is None:
            return
        left = getattr(stock_level, 'available_quantity', getattr(stock_level, 'quantity', 0))
        NotificationsCenterPlugin._stock_alert(
            stock_level,
            'inventory.low_stock',
            'Low stock',
            f'{left} left. Order more soon to avoid running out.',
            'alert-triangle',
        )

    @staticmethod
    def _on_out_of_stock(stock_level=None, **kwargs):
        if stock_level is None:
            return
        NotificationsCenterPlugin._stock_alert(
            stock_level,
            'inventory.out_of_stock',
            'Out of stock',
            'Shoppers can no longer buy it. Add stock or hide it.',
            'x-octagon',
        )

    @staticmethod
    def _on_agent_failed(agent=None, run_id=None, error=None, **kwargs):
        from core.errors.services import redact_secrets
        from plugins.installed.notifications_center.services import notify_all_staff

        notify_all_staff(
            kind='agents.run_failed',
            title=f'Automatic task failed: {agent or "unknown"}',
            body=redact_secrets(str(error or ''))[:500],
            action_url=f'/dashboard/agents/{run_id}/' if run_id else '/dashboard/agents/',
            icon='alert-octagon',
            subject=f'agent:{agent or "unknown"}',
        )

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'daily_summary': {
                    'type': 'boolean',
                    'default': False,
                    'title': 'Email a daily summary',
                    'description': (
                        "One email each morning: yesterday's sales and visits, what waits "
                        'for you today, and what went wrong.'
                    ),
                },
                'daily_summary_hour': {
                    'type': 'integer',
                    'default': 8,
                    'minimum': 0,
                    'maximum': 23,
                    'title': 'Hour to send it',
                    'description': "On the store's clock (Settings, General), from 0 to 23.",
                },
                'daily_summary_emails': {
                    'type': 'string',
                    'default': '',
                    'maxLength': 500,
                    'title': 'Send it to',
                    'description': (
                        'One address, or several with commas between them. Blank sends it to '
                        "the store's owners (superuser accounts)."
                    ),
                    # Sales figures leave the store to whoever is named here.
                    'x-agent-writable': False,
                },
            },
        }

    def contribute_settings_panel(self):
        return SettingsPanel(
            label='Daily summary',
            description='What happened yesterday and what needs you today, by email.',
            schema=self.get_config_schema(),
            category='notifications',
        )

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                slug='all',
                label='Notifications',
                section='developer',
                icon='bell',
                view='plugins.installed.notifications_center.views.notifications_list',
                order=40,
                nav='hidden',
            ),
            DashboardPage(
                slug='preferences',
                label='Notification settings',
                section='developer',
                icon='sliders-horizontal',
                view='plugins.installed.notifications_center.views.preferences',
                order=41,
                nav='hidden',
                url='/dashboard/notifications/preferences/',
            ),
        ]

    def contribute_agent_tools(self) -> list:
        from plugins.installed.notifications_center.agent_tools import (
            notifications_list_tool,
            notifications_update_tool,
        )

        return [notifications_list_tool, notifications_update_tool]
