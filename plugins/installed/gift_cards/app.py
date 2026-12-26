"""Gift cards plugin manifest."""

# Handler uses lazy imports (load-order-safe; the established plugin pattern).
# ruff: noqa: PLC0415
from __future__ import annotations

from morpheus.app import DashboardCard, DashboardPage, Plugin, StorefrontBlock
from morpheus.core import events


class GiftCardsPlugin(Plugin):
    name = 'gift_cards'
    label = 'Gift Cards'
    version = '1.0.0'
    description = (
        'Issue, redeem, and audit gift cards. Append-only ledger; safe '
        'currency math. Storefront redemption hooks into checkout.'
    )
    has_models = True
    # A gift card is sold as a catalog product (the banner's offer reads it).
    requires = ['catalog']

    def contribute_storefront_blocks(self) -> list:
        # The code box in the quick checkout's order summary: every theme's cart
        # sends shoppers there, and a theme writes no gift card markup of its own.
        return [
            StorefrontBlock(
                slot='checkout_summary_extra',
                template='gift_cards/blocks/checkout_box.html',
                priority=40,
                context_keys=['cart'],
            )
        ]

    def ready(self) -> None:
        # GDPR: this app's part of a data export and an erasure.
        from plugins.installed.gift_cards import gdpr  # noqa: PLC0415

        self.register_hook(events.CUSTOMER_DATA_EXPORT, gdpr.on_customer_export, priority=70)
        self.register_hook(events.CUSTOMER_ANONYMISE, gdpr.on_customer_anonymise, priority=50)

        from plugins.installed.gift_cards.context_processors import gift_card_offer

        self.register_hook(events.DASHBOARD_SEARCH, self.on_dashboard_search)
        # The gift card a shopper can buy, for a theme's banner (gone when this app is off).
        self.register_context_processor(gift_card_offer)
        self.register_urls(
            'plugins.installed.gift_cards.urls',
            prefix='dashboard/gift-cards/',
            namespace='gift_cards',
        )
        # Apply the card as a TENDER at checkout — priority 50, AFTER tax(20),
        # shipping(30) and every discount handler (coupon/promo 10, loyalty 45,
        # member 40) have run, so it caps against the true order total
        # (subtotal + tax + shipping − discount) rather than the bare subtotal.
        # (This used to live in promotions@10 and under-applied by tax+shipping
        # — the customer overpaid and balance was stranded; deep-debug #7.)
        self.register_hook(events.CART_CALCULATE_BREAKDOWN, self.on_cart_breakdown, priority=50)
        # An order partly paid with a card keeps its lines (orders/editing.py).
        self.register_hook(events.ORDER_EDIT_BLOCKERS, self.on_order_edit_blockers, priority=50)
        # Contribute the customer's gift-card count + total into the account
        # summary. ACCOUNT_SUMMARY_FIELDS is a filter that only fires while this
        # plugin is enabled, so disabling gift_cards removes the tile — instead
        # of storefront hard-coding the query (ADR 0013, the disable test).
        self.register_hook(events.ACCOUNT_SUMMARY_FIELDS, self.on_account_summary, priority=40)
        # Sellable gift cards: when a paid order contains an item whose SKU is
        # in the configured set, issue one card per unit + email the code.
        self.register_hook(events.ORDER_PAID, self.on_order_paid, priority=60)
        # Re-credit a spent gift card when its order is cancelled — otherwise a
        # cancel refunds only the cash charge and the card balance is lost
        # forever (mirrors loyalty's redemption reversal).
        self.register_hook(events.ORDER_CANCELLED, self.on_order_cancelled, priority=60)
        # Refunds and returns net the card tender OUT of the cash refund, so
        # without this the shopper forfeited it. ORDER_CANCELLED alone only
        # covered the whole-order void.
        self.register_hook(events.PAYMENT_REFUNDED, self.on_payment_refunded, priority=60)

    def on_dashboard_search(self, value, query='', words=None, **kwargs):
        """Gift cards (by code, the email they went to, or their note) in the
        dashboard's search box."""
        from plugins import dashboard_search as ds
        from plugins.installed.gift_cards.models import GiftCard

        ds.create(
            value,
            words,
            'New gift card',
            '/dashboard/gift-cards/new/',
            capability='gift_cards.write',
        )
        return ds.add(
            value,
            GiftCard,
            query,
            words,
            fields=('code', 'issued_to_email', 'note'),
            section='Gift cards',
            kind='gift_card',
            icon='gift',
            capability='gift_cards.write',
            label=lambda g: g.code,
            hint=lambda g: ' · '.join(x for x in (str(g.balance), g.issued_to_email, g.state) if x),
            url=lambda g: f'/dashboard/gift-cards/{g.pk}/',
        )

    def on_order_paid(self, order=None, **kwargs):
        """Issue purchased gift cards on payment (idempotent; fail-soft —
        a card problem must never break webhook processing)."""
        if order is None:
            return
        try:
            from plugins.installed.gift_cards.services import issue_for_order

            issue_for_order(order)
        except Exception as exc:  # noqa: BLE001
            import logging

            logging.getLogger('morpheus.gift_cards').warning(
                'gift-card issuance for order %s failed: %s',
                getattr(order, 'order_number', '?'),
                exc,
                exc_info=True,
            )

    def on_order_cancelled(self, order=None, **kwargs):
        """Re-credit any gift card spent on a cancelled order (idempotent,
        fail-soft — a reversal problem must never block the cancel)."""
        if order is None:
            return
        try:
            from plugins.installed.gift_cards.services import reverse_redemption_for_order

            reverse_redemption_for_order(order)
        except Exception as exc:  # noqa: BLE001
            import logging

            logging.getLogger('morpheus.gift_cards').warning(
                'gift-card reversal for order %s failed: %s',
                getattr(order, 'order_number', '?'),
                exc,
                exc_info=True,
            )

    def on_payment_refunded(self, refund=None, order=None, **kwargs):
        """Prorated re-credit of card tender on a refund/return (idempotent,
        fail-soft — a reversal problem must never break refund processing)."""
        if order is None or refund is None:
            return
        try:
            from plugins.installed.gift_cards.services import refund_redemption_for_order

            refund_redemption_for_order(order, refund)
        except Exception as exc:  # noqa: BLE001
            import logging

            logging.getLogger('morpheus.gift_cards').warning(
                'gift-card refund re-credit for order %s failed: %s',
                getattr(order, 'order_number', '?'),
                exc,
                exc_info=True,
            )

    def on_order_edit_blockers(self, value, order=None, **kwargs):
        """ORDER_EDIT_BLOCKERS: the card's spend was sized to the order as placed,
        and a refund gives it back in proportion to that total."""
        from plugins.installed.gift_cards.models import GiftCardLedger  # noqa: PLC0415

        spent = order is not None and (
            GiftCardLedger.objects.filter(kind='redeem', reference=order.order_number).exists()
        )
        if not spent:
            return value
        return [
            *(value or []),
            'Part of this order was paid with a gift card, so its lines stay as they are.',
        ]

    def on_cart_breakdown(self, value, cart=None, **kwargs):
        """Apply the cart's gift card as a tender against the FINAL total.

        Runs at priority 50, so ``subtotal``/``tax``/``shipping``/``discount``
        are all final: ``remaining = subtotal + tax + shipping − discount`` is
        the true amount owed. The card pays down ``min(balance, remaining)``,
        which is folded into ``discount`` (keeping the existing order model —
        ``order.total`` becomes the residual charged to the payment method) and
        recorded in ``meta['gift_card']`` for the order-creation debit. Currency
        mismatch is skipped silently so a stray card can't 500 the cart. Fail-
        soft — any error leaves the breakdown untouched.
        """
        if cart is None or not isinstance(value, dict):
            return value
        subtotal = value.get('subtotal')
        if subtotal is None:
            return value
        try:
            if not getattr(cart, 'gift_card_id', None):
                return value

            from decimal import Decimal

            from djmoney.money import Money

            gc = cart.gift_card
            currency = str(value.get('currency') or getattr(subtotal, 'currency', 'USD'))
            if not (
                gc
                and gc.state == 'active'
                and str(gc.balance.currency) == currency
                and gc.balance.amount > 0
            ):
                return value

            subtotal_a = Decimal(str(getattr(subtotal, 'amount', 0) or 0))
            shipping_a = Decimal(str(getattr(value.get('shipping'), 'amount', 0) or 0))
            tax_a = Decimal(str(getattr(value.get('tax'), 'amount', 0) or 0))
            discount_a = Decimal(str(getattr(value.get('discount'), 'amount', 0) or 0))
            remaining = subtotal_a + shipping_a + tax_a - discount_a
            if remaining <= 0:
                return value

            applied = min(Decimal(str(gc.balance.amount)), remaining).quantize(Decimal('0.01'))
            meta = value.get('meta') or {}
            meta['gift_card'] = {'code': gc.code, 'amount': str(applied)}
            value['meta'] = meta

            new_discount = (discount_a + applied).quantize(Decimal('0.01'))
            value['discount'] = Money(new_discount, currency)
            new_total = subtotal_a + shipping_a + tax_a - new_discount
            if new_total < 0:
                new_total = Decimal('0')
            value['total'] = Money(new_total.quantize(Decimal('0.01')), currency)
        except Exception as exc:  # noqa: BLE001 — pricing must never crash the cart
            import logging

            logging.getLogger('morpheus.gift_cards').warning(
                'gift-card breakdown application failed: %s', exc, exc_info=True
            )
        return value

    def get_config_schema(self) -> dict:
        return {
            'type': 'object',
            'properties': {
                'sellable_skus': {
                    'type': 'string',
                    'title': 'Gift-card product SKUs',
                    'description': (
                        'Comma-separated SKUs that mean "this order item is a '
                        'gift-card purchase" — each paid unit is issued as a '
                        'card worth its price and emailed to the buyer. '
                        'Create a virtual product with one of these SKUs to '
                        'sell gift cards on the storefront.'
                    ),
                    'default': 'GIFT-CARD',
                },
            },
        }

    def contribute_settings_panel(self):
        from morpheus.app import SettingsPanel

        return SettingsPanel(
            label='Gift cards',
            description='Sell gift cards on the storefront: which SKUs auto-issue a card.',
            schema=self.get_config_schema(),
            category='marketing',
        )

    def contribute_email_templates(self) -> list:
        from morpheus.app import EmailTemplateDef

        return [
            EmailTemplateDef(
                key='gift_card_delivery',
                label='Gift card — delivery',
                default_subject='Your gift card',
                group='Gift cards',
                description='Sent to the buyer with the card code once their order is paid.',
            ),
        ]

    def on_account_summary(self, value, user=None, **kwargs):
        """Fold this customer's active gift cards into the account summary.
        Mutate the dict + return it; fail-soft — never break the account page."""
        if user is None:
            return value
        try:
            from decimal import Decimal

            from djmoney.money import Money

            from plugins.installed.gift_cards.models import GiftCard

            cards = GiftCard.objects.filter(issued_to_customer=user, state='active')
            count = cards.count()
            if count:
                value['gift_card_count'] = count
                total = sum((Decimal(str(c.balance.amount)) for c in cards), Decimal('0'))
                value['gift_card_total'] = Money(total, str(cards.first().balance.currency))
        except Exception as exc:  # noqa: BLE001
            import logging

            logging.getLogger('morpheus.gift_cards').warning(
                'account_summary gift-card fold failed: %s', exc, exc_info=True
            )
        return value

    def contribute_dashboard_cards(self) -> list:
        # A card on the Marketing landing, beside other apps' cards.
        return [
            DashboardCard(
                section='marketing',
                title='Gift cards',
                data='plugins.installed.gift_cards.cards.gift_cards_card',
                url='/dashboard/gift-cards/',
                cta='Manage gift cards',
                icon='gift',
                order=30,
                capability='gift_cards.read',
            )
        ]

    def contribute_dashboard_pages(self) -> list:
        return [
            DashboardPage(
                label='Gift cards',
                slug='gift_cards',
                view='plugins.installed.gift_cards.views.gift_cards_list',
                icon='gift',
                section='marketing',
                order=30,
                # Canonical URL — the routes live under register_urls'
                # dashboard/gift-cards/ prefix; without this override the
                # tab linked the doubled /dashboard/apps/gift_cards/gift_cards/.
                url='/dashboard/gift-cards/',
            ),
        ]

    def contribute_agent_tools(self) -> list:
        from plugins.installed.gift_cards.agent_tools import (
            issue_gift_card_tool,
            lookup_gift_card_tool,
            set_gift_card_active_tool,
        )

        return [issue_gift_card_tool, lookup_gift_card_tool, set_gift_card_active_tool]
