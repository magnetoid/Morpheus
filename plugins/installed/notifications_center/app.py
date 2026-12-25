"""notifications_center plugin manifest."""

from __future__ import annotations

import logging

from morpheus.app import DashboardPage, Plugin
from morpheus.core import MorpheusEvents

logger = logging.getLogger('morpheus.notifications_center')


class NotificationsCenterPlugin(Plugin):
    name = 'notifications_center'
    label = 'Notifications center'
    version = '0.1.0'
    description = (
        'Persistent staff inbox for events that need follow-up — pending '
        'RMAs, low-stock crossings, agent-run failures. Repeats stack, each '
        'notification has a level, staff snooze, archive and mute kinds. '
        'Bell badge in the topbar, full list page in the dashboard.'
    )
    has_models = True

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

    @staticmethod
    def _on_order_received(order=None, **kwargs):
        if order is None:
            return
        try:
            from plugins.installed.notifications_center.services import notify_all_staff

            notify_all_staff(
                kind='orders.new',
                title=f'New order #{order.order_number}',
                body=f'{order.total} from {order.email}',
                action_url=f'/dashboard/orders/{order.order_number}/',
                icon='shopping-bag',
            )
        except Exception:  # noqa: BLE001, S110
            pass

    @staticmethod
    def _on_low_stock(stock_level=None, **kwargs):
        if stock_level is None:
            return
        try:
            from plugins.installed.notifications_center.services import notify_all_staff

            variant = getattr(stock_level, 'variant', None)
            product = getattr(variant, 'product', None) if variant else None
            name = getattr(product, 'name', '') or getattr(variant, 'sku', '') or 'item'
            avail = getattr(stock_level, 'available_quantity', getattr(stock_level, 'quantity', 0))
            notify_all_staff(
                kind='inventory.low_stock',
                title=f'Low stock — {name}',
                body=f'Available: {avail}. Re-order soon to avoid going out of stock.',
                action_url='/dashboard/products/?status=active',
                icon='alert-triangle',
                subject=f'variant:{getattr(variant, "pk", "") or name}',
            )
        except Exception:  # noqa: BLE001, S110
            pass

    @staticmethod
    def _on_out_of_stock(stock_level=None, **kwargs):
        if stock_level is None:
            return
        try:
            from plugins.installed.notifications_center.services import notify_all_staff

            variant = getattr(stock_level, 'variant', None)
            product = getattr(variant, 'product', None) if variant else None
            name = getattr(product, 'name', '') or getattr(variant, 'sku', '') or 'item'
            notify_all_staff(
                kind='inventory.out_of_stock',
                title=f'Out of stock — {name}',
                body='This variant is now unavailable to shoppers. Re-stock or hide it.',
                action_url='/dashboard/products/?status=active',
                icon='x-octagon',
                subject=f'variant:{getattr(variant, "pk", "") or name}',
            )
        except Exception:  # noqa: BLE001, S110
            pass

    @staticmethod
    def _on_agent_failed(agent=None, run_id=None, error=None, **kwargs):
        try:
            from plugins.installed.notifications_center.services import notify_all_staff

            notify_all_staff(
                kind='agents.run_failed',
                title=f'Agent run failed — {agent or "unknown"}',
                body=str(error or '')[:500],
                action_url=f'/dashboard/agents/{run_id}/' if run_id else '/dashboard/agents/',
                icon='alert-octagon',
                subject=f'agent:{agent or "unknown"}',
            )
        except Exception:  # noqa: BLE001, S110
            pass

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
