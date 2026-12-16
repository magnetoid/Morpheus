"""
Payment gateway abstraction.

`PaymentGateway` is the ABC every payment provider implements. The
`gateway_registry` collects providers; the rest of the platform talks to
the abstraction, not Stripe directly.

Adapter shape:

    class FooGateway(PaymentGateway):
        slug = 'foo'
        label = 'Foo Pay'

        def create_payment_intent(self, *, order, **kw): ...
        def capture(self, *, transaction, **kw): ...
        def refund(self, *, transaction, amount, **kw): ...
        def webhook_verify(self, *, body, signature): ...

Plugins register their gateway in `ready()`:

    from plugins.installed.payments.gateway import gateway_registry
    gateway_registry.register(StripeGateway())
"""

# ruff: noqa: PLC0415
# Inline import in enabled_gateways() is intentional — avoids a
# gateway.py ↔ models.py import cycle at module load.
from __future__ import annotations

import logging
from abc import ABC, abstractmethod

logger = logging.getLogger('morpheus.payments')


class PaymentGateway(ABC):
    """Abstract payment provider. Plugins subclass + register an instance."""

    slug: str = ''
    label: str = ''
    supports_refunds: bool = True
    supports_webhooks: bool = True
    # Offered only to staff (a sandbox method a merchant uses to test checkout).
    staff_only: bool = False
    # Paid to the courier when the parcel arrives (cash on delivery): offered
    # only while every line of the order ships, so never for a download.
    paid_on_delivery: bool = False
    # The customer's company pays later on agreed terms. Its own app switches it on
    # (``offered_to``), only the customer, signed in, may choose it, and it writes
    # itself on the order once its limit allows: an order marked with a method paid
    # later delivers its downloads at once.
    on_credit: bool = False

    def offered_to(self, user) -> bool:
        """Whether ``user`` (None: a guest) may choose this method."""
        return True

    def label_for(self, user) -> str:
        """What checkout calls it for ``user``."""
        return self.label

    def is_configured(self) -> bool:
        """Whether this gateway can take a payment right now.

        A gateway without its credentials (no Stripe keys, no bank details)
        must not be offered at checkout: shoppers would pick it, or get it as
        the default, and hit an error at the payment step.
        """
        return True

    @abstractmethod
    def create_payment_intent(self, *, order, **kwargs) -> dict:
        """Return {success: bool, client_secret?: str, transaction_id?: str, error?: str}."""

    def capture(self, *, transaction, **kwargs) -> dict:
        """Capture a previously authorised payment (delayed-capture providers).

        Fails closed like ``refund()``: a gateway that does not implement
        capture must never report money captured that it never took.
        """
        return {'success': False, 'error': 'capture not supported by this gateway'}

    def void(self, *, transaction, **kwargs) -> dict:
        """Release a held authorization without charging it. Fails closed:
        a gateway that cannot release a hold never reports one released."""
        return {'success': False, 'error': 'releasing a payment is not supported by this gateway'}

    def refund(self, *, transaction, amount, **kwargs) -> dict:
        return {'success': False, 'error': 'Not implemented'}

    def webhook_verify(self, *, body: bytes, signature: str) -> dict | None:
        """Return parsed webhook event dict, or None if signature invalid."""
        return None


class GatewayRegistry:
    def __init__(self) -> None:
        self._gateways: dict[str, PaymentGateway] = {}

    def register(self, gateway: PaymentGateway) -> None:
        if not gateway.slug:
            return
        self._gateways[gateway.slug] = gateway

    def unregister(self, slug: str) -> None:
        self._gateways.pop(slug, None)

    def get(self, slug: str) -> PaymentGateway | None:
        return self._gateways.get(slug)

    def all(self) -> list[PaymentGateway]:
        return list(self._gateways.values())

    def enabled_gateways(self, *, user=None, ships: bool = True) -> list[PaymentGateway]:
        """Registered gateways that are switched on, set up, and offered to ``user``.

        Backs the checkout payment-method picker AND server-side
        validation of the submitted slug (see
        ``payments.services.routing``): checkout resolves the chosen
        gateway against this list and falls back to ``default()`` for an
        empty / unknown / disabled slug. ``ships=False`` (a line that does
        not go out in a parcel, such as a download) leaves out a method
        paid on delivery.
        """
        from plugins.installed.payments.models import is_enabled

        is_staff = bool(getattr(user, 'is_staff', False))
        return [
            g
            for g in self._gateways.values()
            if (g.on_credit or is_enabled(g.slug))
            and (is_staff or not g.staff_only)
            and (ships or not g.paid_on_delivery)
            and _configured(g)
            and _offered(g, user)
        ]

    def sells_on_credit(self) -> bool:
        """Whether some customer may pay later here; says nothing about who."""
        return any(g.on_credit and _configured(g) for g in self._gateways.values())

    def default(self, *, user=None, ships: bool = True) -> PaymentGateway | None:
        """Stripe when it can take payments, else the first working method.

        A staff-only method, or one on credit, is the default only when nothing else is offered;
        ``None`` means the store cannot take a payment at all.
        """
        offered = self.enabled_gateways(user=user, ships=ships)
        for g in offered:
            if g.slug == 'stripe':
                return g
        return next((g for g in offered if not g.staff_only and not g.on_credit), None) or (
            offered[0] if offered else None
        )


def _configured(gateway: PaymentGateway) -> bool:
    try:
        return bool(gateway.is_configured())
    except Exception:  # noqa: BLE001 — a broken check means "not ready", never a 500
        logger.warning('payments: %s.is_configured() failed', gateway.slug, exc_info=True)
        return False


def _offered(gateway: PaymentGateway, user) -> bool:
    try:
        return bool(gateway.offered_to(user))
    except Exception:  # noqa: BLE001 — as above: not offered, never a 500
        logger.warning('payments: %s.offered_to() failed', gateway.slug, exc_info=True)
        return False


gateway_registry = GatewayRegistry()
