"""
Morpheus CMS — Hook Registry
The event bus that connects all plugins without tight coupling.
"""

# ruff: noqa: PLC0415, I001
# PLC0415: inline imports are intentional throughout this module — they
# guard against Django app-registry not being ready during settings import.
# I001: the import-order inside helper functions follows the lazy-load
# pattern, not module-top ordering.

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

logger = logging.getLogger('morpheus.hooks')


class HookRegistry:
    """
    Lightweight ordered event bus.

    Usage:
        # Register (in plugin.ready()):
        hook_registry.register('order.placed', handler, priority=10)

        # Fire (in service layer):
        hook_registry.fire('order.placed', order=order)

        # Filter (transform a value through a chain):
        price = hook_registry.filter('product.price', value=base_price, product=product)
    """

    def __init__(self):
        # { event_name: [ (priority, handler, mode, plugin), ... ] }
        # mode is 'sync' (default, runs in-request) or 'async' (deferred to
        # Celery so the request can return immediately). plugin is the owning
        # plugin name (None for core-owned handlers); a handler owned by an
        # INACTIVE plugin is skipped at fire/filter time — that's how a
        # disabled plugin's contributed cards/KPIs/feed items disappear (ADR
        # 0023), since deactivate() intentionally does not unwind ready()-wired
        # hooks.
        self._handlers: dict[str, list[tuple[int, Callable, str, str | None]]] = defaultdict(list)
        # Predicate (plugin_name) -> bool, set once by plugins.registry at boot
        # so core/hooks never imports plugins.* (keeps the core boundary clean).
        self._active_check: Callable[[str], bool] | None = None

    def set_active_check(self, fn: Callable[[str], bool]) -> None:
        """Wire the 'is this plugin active?' predicate (plugins.registry.is_active).
        Until set, no handler is gated (every handler runs — the boot default)."""
        self._active_check = fn

    @staticmethod
    def _unpack(entry: tuple) -> tuple[int, Callable, str, str | None]:
        """Normalise a handler entry to (priority, handler, mode, plugin),
        tolerating legacy 2-tuples (priority, handler) and 3-tuples (…, mode)."""
        priority, handler = entry[0], entry[1]
        mode = entry[2] if len(entry) > 2 else 'sync'
        plugin = entry[3] if len(entry) > 3 else None
        return priority, handler, mode, plugin

    def _owner_inactive(self, plugin: str | None) -> bool:
        """True when the handler is owned by a currently-disabled plugin."""
        return bool(plugin) and self._active_check is not None and not self._active_check(plugin)

    def register(
        self,
        event: str,
        handler: Callable,
        priority: int = 50,
        mode: str = 'sync',
        plugin: str | None = None,
    ) -> None:
        """Register a handler for an event. Lower priority = runs first.

        ``mode='sync'`` (default): handler runs in-request, in priority order.
        ``mode='async'``: handler runs on a Celery worker after the request
        returns. Use for analytics, embeddings, marketing emails, anything
        not in the critical path. Critical side effects (inventory decrement,
        order state transitions, fulfillment) must stay sync.

        An async handler gets the event's arguments as JSON: a model instance
        arrives as ``{'id', 'model', ...}`` (see ``_serialize_payload``), so
        the handler reads the row again by its id. When the task cannot be
        queued the handler runs in-request instead, with a WARNING.
        """
        if mode not in ('sync', 'async'):
            raise ValueError(f"Invalid hook mode {mode!r} — must be 'sync' or 'async'.")
        # A new sorted list, never a sort in place: `list.sort` empties the list
        # while it runs, and an app's ready() can run at request time in any
        # worker (`AppRegistry.reconcile`), so a thread firing this event then
        # would find no handlers at all (tax, stock, the second factor).
        self._handlers[event] = sorted(
            [*self._handlers[event], (priority, handler, mode, plugin)], key=lambda x: x[0]
        )
        logger.debug(
            'Hook registered: %s → %s (priority=%d, mode=%s)',
            event,
            handler.__qualname__,
            priority,
            mode,
        )

    def unregister(self, event: str, handler: Callable) -> None:
        """Remove a handler from an event."""
        self._handlers[event] = [entry for entry in self._handlers[event] if entry[1] != handler]

    def fire(self, event: str, *, raise_errors: bool = False, **kwargs: Any) -> list[Any]:
        """
        Fire an event. All registered handlers are called in priority order.
        Sync handlers run in-request; async handlers are enqueued to Celery.
        Also dispatches asynchronous HTTP webhooks to Remote Plugins.
        Returns list of non-None return values from SYNC handlers only
        (async handlers return their results to the worker, not the caller).

        A raising handler is logged and skipped, so one app cannot break another.
        ``raise_errors=True`` is for work that must be whole or not at all (a GDPR
        erasure): the exception reaches the caller, who rolls everything back.
        """
        results: list[Any] = []

        # A staff alert is for the store's own staff. One can be about a webhook that
        # failed, and telling an endpoint subscribed to '*' would fail again, for ever.
        if event != MorpheusEvents.STAFF_ALERT:
            self._dispatch_remote(event, kwargs)

        for entry in self._handlers.get(event, []):
            _priority, handler, mode, plugin = self._unpack(entry)
            # A disabled plugin's handlers must not fire — this is what makes a
            # contributed surface vanish on disable (ADR 0023).
            if self._owner_inactive(plugin):
                continue

            if mode == 'async':
                self._enqueue_async(event, handler, kwargs)
                continue

            try:
                result = handler(**kwargs)
            except Exception as e:  # noqa: BLE001 — handler isolation, logged with traceback
                logger.error(
                    'Hook handler error: event=%s handler=%s error=%s',
                    event,
                    handler.__qualname__,
                    e,
                    exc_info=True,
                )
                if raise_errors:
                    raise
                continue
            if result is not None:
                results.append(result)
        return results

    @staticmethod
    def _handler_path(handler: Callable) -> str:
        return f'{handler.__module__}.{handler.__qualname__}'

    def async_handler(self, event: str, handler_path: str) -> Callable | None:
        """The ``mode='async'`` handler of ``event`` that goes by this name in
        this process, or None: nothing subscribed under it here, or its app is
        switched off. The Celery task that runs async handlers asks this. Two
        async handlers of one event need different names (two lambdas made in
        one function share one): the first is the one that runs."""
        for entry in self._handlers.get(event, []):
            _priority, handler, mode, plugin = self._unpack(entry)
            if mode != 'async' or self._handler_path(handler) != handler_path:
                continue
            return None if self._owner_inactive(plugin) else handler
        return None

    def _enqueue_async(self, event: str, handler: Callable, kwargs: dict) -> None:
        """Send a hook-handler invocation to Celery.

        Falls back to sync execution if Celery is unavailable or if the
        kwargs aren't JSON-serialisable — degrading gracefully is more
        important than purity.
        """
        try:
            from core.tasks import run_hook_handler_async

            handler_path = self._handler_path(handler)
            # Best-effort serialisation check — bail to sync if anything's
            # non-trivial (Model instances, Decimal, datetime).
            serialisable = self._serialize_payload(kwargs)
            run_hook_handler_async.delay(event, handler_path, serialisable)
        except Exception as exc:  # noqa: BLE001 — never break the fire path
            logger.warning(
                'async hook dispatch failed for %s → %s; falling back to sync: %s',
                event,
                handler.__qualname__,
                exc,
            )
            try:
                handler(**kwargs)
            except Exception as e:  # noqa: BLE001
                logger.error(
                    'async-fallback-sync hook handler error: event=%s handler=%s error=%s',
                    event,
                    handler.__qualname__,
                    e,
                    exc_info=True,
                )

    def filter(self, event: str, value: Any, *, raise_errors: bool = False, **kwargs: Any) -> Any:
        """
        Filter an event — each handler receives the (potentially modified) value
        and returns a new value. Builds a transformation pipeline.

        Filters are ALWAYS sync — the value has to flow through synchronously
        for the caller to receive the transformed result. async mode on a
        filter is rejected at registration time? — not yet; for now we
        silently treat any handler registered for a filter event as sync.

        By default a raising handler is isolated (logged and skipped) so one
        buggy subscriber can't break the pipeline. Pass ``raise_errors=True``
        for *security-critical* filters (e.g. the MFA second-factor gate) that
        must fail CLOSED: a handler exception propagates to the caller instead
        of being swallowed and read as "no transformation".
        """
        for entry in self._handlers.get(event, []):
            _priority, handler, _mode, plugin = self._unpack(entry)
            if self._owner_inactive(plugin):
                continue
            try:
                result = handler(value=value, **kwargs)
            except Exception as e:  # noqa: BLE001 — filter isolation, logged with traceback
                logger.error(
                    'Hook filter error: event=%s handler=%s error=%s',
                    event,
                    handler.__qualname__,
                    e,
                    exc_info=True,
                )
                if raise_errors:
                    raise
                continue
            if result is not None:
                value = result
        return value

    # ── Internal helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _serialize_payload(kwargs: dict[str, Any]) -> dict[str, Any]:
        import decimal
        import json as _json
        from django.core.files.uploadedfile import UploadedFile
        from django.core.serializers.json import DjangoJSONEncoder
        from django.db import models
        from django.db.models.query import QuerySet

        from django.http import HttpRequest

        class WebhookEncoder(DjangoJSONEncoder):
            def default(self, o):  # noqa: PLR0911 — one return per known type
                if isinstance(o, models.Model):
                    # The identifying fields a receiver needs, never a record dump.
                    # A field the caller deferred is skipped: reading it would query
                    # on every fire (this runs before any endpoint is known).
                    out = {'id': str(o.pk), 'model': o.__class__.__name__}
                    deferred = o.get_deferred_fields()
                    for attr in ('order_number', 'sku', 'email', 'name', 'slug', 'status'):
                        if attr in deferred:
                            continue
                        try:
                            v = getattr(o, attr, None)
                        except Exception:  # noqa: BLE001, S112 — a property that raises names nothing
                            continue
                        if isinstance(v, (str, int, float, bool)):
                            out[attr] = v
                    return out
                if isinstance(o, QuerySet):
                    return [{'id': str(obj.pk), 'model': obj.__class__.__name__} for obj in o]
                if isinstance(o, decimal.Decimal):
                    return str(o)
                if hasattr(o, 'amount') and hasattr(o, 'currency'):  # MoneyField
                    return {'amount': str(o.amount), 'currency': str(o.currency)}
                # WSGIRequest / ASGIRequest aren't JSON-serialisable. Hook
                # kwargs (e.g. agent.run.started) sometimes carry the
                # request through for downstream handlers — we don't want
                # to ship the whole object to a webhook anyway. Send a
                # minimal pointer (path + method) instead so subscribers
                # still know which request triggered the event.
                if isinstance(o, HttpRequest):
                    return {
                        'type': 'http_request',
                        'path': getattr(o, 'path', ''),
                        'method': getattr(o, 'method', ''),
                    }
                # The dashboard's form-saved hooks pass request.FILES along for
                # the contributors that store them; a webhook gets what the file
                # is, never its bytes. Unknown, it failed the whole remote
                # dispatch of every form saved with an image (2026-10-10).
                if isinstance(o, UploadedFile):
                    return {
                        'type': 'file',
                        'name': o.name,
                        'size': o.size,
                        'content_type': getattr(o, 'content_type', '') or '',
                    }
                return super().default(o)

        return _json.loads(_json.dumps(kwargs, cls=WebhookEncoder))

    def _dispatch_remote(self, event: str, kwargs: dict[str, Any]) -> None:
        """
        Serialize the event payload and dispatch to (a) any subscribed
        WebhookEndpoints via Celery and (b) the transactional outbox for the
        NATS publisher. Designed to fail-soft: a broken webhook config must
        never break local handlers.
        """
        try:
            from django.apps import apps

            if not apps.ready:
                return
            from core.models import OutboxEvent, WebhookEndpoint
        except ImportError as e:  # apps not loaded yet (e.g. during settings import)
            logger.debug('Skipping remote dispatch for %s — apps not ready: %s', event, e)
            return

        import os

        # Who would read the payload? Decided first: a store with no endpoint for
        # this event and no outbox used to serialise every payload (a JSON dump,
        # a load, and a query for any queryset in it) and throw the result away.
        matching: list = []
        try:
            from django.core.cache import cache
            from django.db import transaction

            # Skip the per-fire endpoint query on the common path (no webhooks
            # configured). Cached for 30s so a newly-added endpoint is picked up
            # quickly without hitting the DB on every hot-path event (cart-add,
            # product-view, …). None on a cache backend miss → fall through and
            # query, so correctness never depends on the cache.
            has_webhooks = cache.get('core:has_active_webhooks')
            if has_webhooks is None:
                has_webhooks = WebhookEndpoint.objects.filter(is_active=True).exists()
                cache.set('core:has_active_webhooks', has_webhooks, 30)
            endpoints = WebhookEndpoint.objects.filter(is_active=True) if has_webhooks else []
            for ep in endpoints:
                # A row whose `events` is not a list must not cost the others theirs.
                events = ep.events if isinstance(ep.events, (list, tuple)) else ()
                if event in events or '*' in events:
                    matching.append(ep)
        except Exception as e:  # noqa: BLE001 — DB outage must not break local handlers
            logger.warning('Webhook dispatch failed for %s: %s', event, e, exc_info=True)

        to_outbox = bool(os.environ.get('NATS_URL'))
        if not matching and not to_outbox:
            return

        try:
            payload = self._serialize_payload(kwargs)
        except (TypeError, ValueError) as e:
            logger.error(
                'Failed to serialize payload for event=%s: %s',
                event,
                e,
                exc_info=True,
            )
            return

        try:
            for endpoint in matching:
                # Defer the Celery enqueue until the surrounding DB transaction
                # commits, so a request that rolls back can't emit a phantom
                # webhook. on_commit runs the callback immediately when no atomic
                # block is open, so the non-transactional path is unchanged. Bind
                # url/secret as defaults to dodge the late-binding closure trap.
                transaction.on_commit(lambda ep=endpoint: self._deliver_one(ep, event, payload))
        except Exception as e:  # noqa: BLE001 — DB outage must not break local handlers
            logger.warning('Webhook dispatch failed for %s: %s', event, e, exc_info=True)

        # Only write the transactional outbox when NATS is actually configured
        # to drain it. Prod ships without NATS, so this row would otherwise be
        # written on EVERY hook fire (cart-add, product-view, login, …) and NEVER
        # consumed — the table grew unbounded with the store's traffic. When NATS
        # is deployed, the outbox resumes; the only loss is transient events fired
        # while it was off, which have no consumer anyway.
        if to_outbox:
            try:
                OutboxEvent.objects.create(event_type=event, payload=payload)
            except Exception as e:  # noqa: BLE001 — outbox failure logged, do not abort
                logger.warning('Outbox write failed for %s: %s', event, e, exc_info=True)

    def _deliver_one(self, endpoint, event_name: str, payload: dict) -> None:
        """One endpoint, one delivery: a delivery owner (webhooks_ui) takes it
        through WEBHOOK_DELIVER, else core posts. Exactly one path runs."""
        taken = self.filter(
            MorpheusEvents.WEBHOOK_DELIVER,
            False,
            endpoint=endpoint,
            event_name=event_name,
            payload=payload,
        )
        if taken is True:
            return
        from core.tasks import dispatch_webhook

        dispatch_webhook.delay(endpoint.url, endpoint.secret, event_name, payload)

    def has_handlers(self, event: str) -> bool:
        return bool(self._handlers.get(event))

    def list_handlers(self, event: str) -> list[str]:
        out: list[str] = []
        for entry in self._handlers.get(event, []):
            handler = entry[1]
            out.append(handler.__qualname__)
        return out

    def events_of(self, plugin: str) -> list[str]:
        """Every event a plugin's handlers listen to, sorted (the Help page's
        technical details). Empty for an app whose ready() has not run."""
        return sorted(
            event
            for event, entries in list(self._handlers.items())
            if any(entry[3] == plugin for entry in entries)
        )

    def clear(self, event: str | None = None) -> None:
        """Clear handlers. If event is None, clears all."""
        if event:
            self._handlers.pop(event, None)
        else:
            self._handlers.clear()


# Global singleton — import this everywhere
hook_registry = HookRegistry()


# ── Standard Morph events ─────────────────────────────────────────────────────
#
# The catalogue below is the canonical contract for every built-in hook
# event: when it fires, what kwargs flow through, and (for filter events)
# what `value` is. Subscribers depend on these names + payload shapes —
# don't rename in place, deprecate and add new constants.
#
# Two flavours:
#   * **fire** events     — fan-out, no return value used.
#                            Subscribers run for side effects only.
#   * **filter** events   — pipeline, each handler returns a (possibly
#                            modified) `value` that's passed to the next.
#
# String value is the over-the-wire name (also used by webhooks, NATS,
# and remote plugins) — that's the stable bit. The Python attribute on
# this class is just a typed alias.


class MorpheusEvents:
    """Catalogue of all built-in hook events."""

    # ── Orders (fire) ──────────────────────────────────────────────────────
    # ORDER_PLACED      — kwargs: order=Order. Customer's order has been
    #                      created from cart. Inventory reserved. Payment
    #                      not yet captured.
    # ORDER_CONFIRMED   — kwargs: order=Order. Reserved. Currently unused.
    # ORDER_PAID        — kwargs: order=Order. Payment captured. Fired
    #                      EXACTLY ONCE per order via the select_for_update
    #                      gate in payments.services.stripe. Subscribers:
    #                      inventory commit, CDP rollups, digital token
    #                      mint, transactional email, webhook fanout.
    # ORDER_CANCELLED   — kwargs: order=Order. Releases stock reservation.
    # ORDER_FULFILLED   — kwargs: order=Order. Every unit that ships is in a
    #                      parcel (orders' FSM signal, on fulfil or ship).
    # ORDER_DELIVERED   — kwargs: order=Order. The order reached 'delivered'
    #                      (orders' FSM signal). post_purchase re-times its
    #                      follow-ups from the delivery.
    # FULFILLMENT_CREATED — kwargs: order=Order, fulfillment=Fulfillment,
    #                      complete=bool, announced=bool. A parcel was recorded,
    #                      after commit (orders.fulfilment.create_fulfillment).
    #                      ``announced``: ORDER_FULFILLED fired with it (this
    #                      parcel took the order to fulfilled or shipped).
    #                      core.emails decides from it, the parcel count and
    #                      orders' ``parcel_emails`` setting which email goes out.
    # FULFILLMENT_TRACKING_ADDED — kwargs: order=Order, fulfillment=Fulfillment.
    #                      A parcel recorded without tracking got it later, after
    #                      commit (shipping: a label bought for the parcel).
    #                      core.emails sends the buyer the parcel's tracking.
    # ORDER_WITHDRAWAL_REQUESTED — kwargs: order=Order, withdrawal=WithdrawalNotice.
    #                      A customer withdrew from the contract (orders.withdrawal,
    #                      EU CRD Art. 11a), after commit; the order is cancelled
    #                      or a return requested by then. returns_portal emails
    #                      the acknowledgement and stamps ``acknowledged_at``.
    ORDER_PLACED = 'order.placed'
    ORDER_CONFIRMED = 'order.confirmed'
    ORDER_PAID = 'order.paid'
    ORDER_CANCELLED = 'order.cancelled'
    ORDER_FULFILLED = 'order.fulfilled'
    ORDER_DELIVERED = 'order.delivered'
    # ORDER_RECEIVED    — kwargs: order=Order. An order the store should now
    #                      act on: paid, its card held, or placed with an
    #                      offline method. Fired once per order by
    #                      orders/alerts.py:announce. Subscribers: the staff
    #                      bell (notifications_center), the store's new-order
    #                      email (orders).
    ORDER_RECEIVED = 'order.received'
    FULFILLMENT_CREATED = 'fulfillment.created'
    FULFILLMENT_TRACKING_ADDED = 'fulfillment.tracking_added'
    ORDER_WITHDRAWAL_REQUESTED = 'order.withdrawal_requested'
    # Fired by name until v0.219.0, so nothing could list them. Kwargs: return_request
    #   (or refund), actor; fired by orders/refunds.py. DIGITAL_TOKENS_ISSUED: order, tokens.
    RETURN_REQUESTED = 'return.requested'
    RETURN_APPROVED = 'return.approved'
    RETURN_REJECTED = 'return.rejected'
    RETURN_REFUNDED = 'return.refunded'
    REFUND_REQUESTED = 'refund.requested'
    DIGITAL_TOKENS_ISSUED = 'digital.tokens_issued'
    # SUBSCRIPTION_CANCELLED / _PAUSED / _RESUMED — action, kwargs: subscription,
    #   by ('customer' | 'staff' | 'agent'), at_period_end (cancel only). Fired by
    #   subscriptions.self_service after commit, once the provider (if any) agreed.
    SUBSCRIPTION_CANCELLED = 'subscription.cancelled'
    SUBSCRIPTION_PAUSED = 'subscription.paused'
    SUBSCRIPTION_RESUMED = 'subscription.resumed'

    # ── Stock gate (filter, fail-closed) ───────────────────────────────────
    # ORDER_RESERVE_STOCK — value=int, kwargs: order=Order. Fired via
    #   `filter(..., raise_errors=True)` INSIDE create_from_cart's transaction,
    #   before ORDER_PLACED. The inventory plugin's subscriber reserves stock and
    #   raises InsufficientStockError on a short, which propagates and rolls back
    #   the order (the plain ORDER_PLACED bus swallows handler exceptions, so a
    #   reservation fired there could never actually block checkout → oversell).
    #   No subscriber (inventory disabled) → value passes through, order proceeds.
    ORDER_RESERVE_STOCK = 'order.reserve_stock'

    # ── Editing a placed order (orders/editing.py, v0.201.0) ───────────────
    # OFFLINE_GATEWAYS — filter, value=list of payment method slugs paid later by
    #   design, no kwargs. An app appends its own method (b2b: net_terms), read by
    #   orders/offline.py: such an order is no abandoned checkout.
    OFFLINE_GATEWAYS = 'payment.offline_gateways'  # filter

    # ORDER_EDIT_BLOCKERS — filter, value=list of str, kwargs: order=Order. An
    #   app appends why this order's lines must stay as they are, in words for
    #   the merchant: gift_cards and loyalty_points (part of it was paid with a
    #   card or points), marketplace (it is split between vendors), payments (a
    #   card payment was started for its amount). Any reason refuses the edit.
    ORDER_EDIT_BLOCKERS = 'order.edit_blockers'  # filter
    # ORDER_REBUILD_STOCK — filter, value=int, kwargs: order=Order. Fired with
    #   `raise_errors=True` inside the edit's transaction, after the lines were
    #   rewritten: inventory gives back what the order held and holds its new
    #   lines, raising InsufficientStockError on a short, which rolls the edit back.
    ORDER_REBUILD_STOCK = 'order.rebuild_stock'  # filter
    # ORDER_TAX_QUOTE — filter, value=None, kwargs: lines (objects with
    #   unit_price, quantity, product, variant), address (dict), discount and
    #   shipping (Money). The tax app answers {'tax': Money, 'tax_lines': [...],
    #   'tax_included': [...]} as checkout would charge those lines today; left
    #   None (no tax app) the edited order carries no tax.
    ORDER_TAX_QUOTE = 'order.tax_quote'  # filter
    # ORDER_EDITED — fire, after commit. kwargs: order=Order, changes=list of
    #   {'sku', 'name', 'before', 'after'} (units), previous_total=Money,
    #   notify=bool (email the customer), note=str, actor. core.emails sends
    #   "your order was updated" when `notify`; orders refreshes the customer's totals.
    ORDER_EDITED = 'order.edited'  # fire

    # ── Payments (fire) ────────────────────────────────────────────────────
    # PAYMENT_CAPTURED  — kwargs: payment=PaymentTransaction, order=Order. The
    #                     money was taken (at checkout, or later from a held
    #                     authorization: payments' capture_mode).
    # PAYMENT_FAILED    — kwargs: payment=PaymentTransaction, order=Order,
    #                     error=str. A card payment was declined or failed
    #                     (the Stripe webhook), once per transaction, after its
    #                     row is saved. orders records it on the timeline.
    # PAYMENT_CAPTURE_MODE — filter, value=str ('immediate' | 'first_parcel' |
    #                     'all_shipped' | 'manual'), kwargs: order=Order. When
    #                     the order's card payment is taken. Asked once per
    #                     order as its payment starts (payments.services.capture);
    #                     the answer is kept on order.metadata['capture_mode'].
    #                     The value comes in as the payments setting; an app may
    #                     answer per order. An unknown answer counts as
    #                     'immediate'.
    # PAYMENT_LINK_DEADLINE — filter, value=datetime|None, kwargs: order=Order,
    #                     reason=str ('draft' | 'link' | 'failed'). How long an
    #                     order waits for a payment link to be used before the
    #                     unpaid-order sweep cancels it (orders.payment_deadline).
    #                     The value comes in as now + the orders setting
    #                     payment_link_hours, or None (no deadline) when it is 0;
    #                     an app may answer per order. An answer that is not a
    #                     datetime or None keeps the setting's.
    # PAYMENT_REFUNDED  — kwargs: refund=Refund, order=Order, amount=Money,
    #                     actor=User|None. Fired by RefundService.process()
    #                     for every refund (admin-initiated OR return-driven).
    # STRIPE_WEBHOOK_EVENT — fire, kwargs: event_type=str, payload=dict (the full
    #                     Stripe event payload; named ``payload`` not ``event``
    #                     because fire() reserves ``event`` for the event name).
    #                     Fired by
    #                     payments.services.stripe.process_webhook for every
    #                     Stripe event type payments does NOT own itself (it
    #                     handles payment_intent.succeeded, .payment_failed,
    #                     .amount_capturable_updated and .canceled). Lets an OPTIONAL
    #                     consumer plugin (subscriptions' billing reconciler)
    #                     react to invoice.* / customer.subscription.* WITHOUT
    #                     payments importing it. Idempotent: the
    #                     StripeWebhookEvent unique-id guard upstream means a
    #                     redelivered event never re-fires. Fail-soft: the bus
    #                     isolates a broken subscriber.
    PAYMENT_CAPTURED = 'payment.captured'
    PAYMENT_FAILED = 'payment.failed'
    PAYMENT_CAPTURE_MODE = 'payment.capture_mode'  # filter
    PAYMENT_LINK_DEADLINE = 'payment.link_deadline'  # filter
    PAYMENT_REFUNDED = 'payment.refunded'
    STRIPE_WEBHOOK_EVENT = 'payments.stripe_webhook_event'  # fire

    # ── Cart (fire) ────────────────────────────────────────────────────────
    # CART_CREATED      — kwargs: cart=Cart. Nothing fires it, nor CART_UPDATED:
    #                     both stay because an app outside this tree may name
    #                     them (docs/API_STABILITY.md: a minor never removes).
    # CART_UPDATED      — kwargs: cart=Cart.
    # CART_ABANDONED    — kwargs: cart=Cart, email=str|None. Fired by
    #                     cart_abandonment/tasks.py and inventory/tasks.py
    #                     after a configurable idle period. Subscribers
    #                     handle recovery email, AI cart-summary,
    #                     CRM follow-up tasks. `email` is None when the
    #                     cart has no customer and no captured email.
    # ADD_TO_CART       — kwargs: cart=Cart, item=CartItem, product=Product,
    #                      variant=ProductVariant|None, quantity=int. Fires
    #                      from storefront cart_add view AFTER the item is
    #                      persisted. Subscribers: GA4 add_to_cart event.
    # REMOVE_FROM_CART  — kwargs: cart=Cart, item=CartItem (pre-delete),
    #                      product=Product, quantity=int.
    # BEGIN_CHECKOUT    — kwargs: cart=Cart, customer=User|None. Fires once
    #                      per session when the customer hits /checkout/.
    CART_CREATED = 'cart.created'
    CART_UPDATED = 'cart.updated'
    CART_ABANDONED = 'cart.abandoned'
    ADD_TO_CART = 'cart.item_added'
    REMOVE_FROM_CART = 'cart.item_removed'
    BEGIN_CHECKOUT = 'checkout.started'

    # ── Filters ───────────────────────────────────────────────────────────
    # CART_CALCULATE_BREAKDOWN — value=dict (subtotal/shipping/tax/discount/
    #                            total/currency/meta), kwargs: cart, address,
    #                            billing_address, shipping_rate_id, coupon,
    #                            channel, customer. CANONICAL cart pricing
    #                            event. Subscribers (promotions, shipping,
    #                            tax) layer their components onto the dict.
    # PRODUCT_CALCULATE_PRICE  — value=Money, kwargs: product, customer, variant.
    #                            Lets AI dynamic pricing / B2B price lists
    #                            adjust the displayed price.
    # CART_CALCULATE_TOTAL     — DEPRECATED. Predecessor to BREAKDOWN.
    #                            Retained as a constant for any external
    #                            plugin still subscribed; OrderService no
    #                            longer fires it. Will be removed once the
    #                            in-tree subscribers are migrated (done).
    # ACCOUNT_SUMMARY_FIELDS    — value=dict, kwargs: user=Customer. The
    #                             account-home summary dict (orders_count,
    #                             pending_returns, … see storefront
    #                             account._account_summary). Each plugin
    #                             subscriber folds ITS OWN field(s) into the
    #                             dict and returns it, so a disabled plugin's
    #                             tile simply never appears. Fail-soft: the
    #                             hook bus isolates a broken handler. This is
    #                             how a plugin contributes an account-home
    #                             tile without storefront editing its summary.
    # CUSTOMER_DETAIL_PANELS    — value=list[dict], kwargs: customer=Customer,
    #                             request=HttpRequest. The dashboard
    #                             customer-detail page (admin_dashboard
    #                             customer_edit) exposes this slot. Each
    #                             plugin subscriber appends ITS OWN panel dict
    #                             — {'label': str, 'html': SafeString,
    #                             'priority': int} — and returns the list, so
    #                             a disabled plugin's panel simply never
    #                             appears. marketplace contributes a Vendor
    #                             on/off panel; affiliates an Affiliate one.
    #                             admin_dashboard has ZERO vendor/affiliate
    #                             code. Fail-soft: the hook bus isolates a
    #                             broken handler so one bad panel can't break
    #                             the customer page.
    CART_CALCULATE_BREAKDOWN = 'cart.calculate_breakdown'  # filter
    PRODUCT_CALCULATE_PRICE = 'product.calculate_price'  # filter
    # PRODUCT_LIST_REORDER — filter, value=list[Product]. Per-visitor
    #   merchandising reorders a storefront product list by purchase-propensity.
    #   kwargs: request=HttpRequest, surface=str ('author'|'facet'|'related'|…).
    #   Subscribed by the personalisation plugin; consent-gated, no-op otherwise.
    PRODUCT_LIST_REORDER = 'product.list.reorder'  # filter

    # LISTING_FACETS — filter, value={'queryset': QuerySet[Product], 'facets': list,
    #   'sorts': list, 'chosen': dict}, kwargs: params (the request's QueryDict),
    #   surface ('product_list'). Fired by the storefront's product list after its
    #   own filters, before sorting and pagination. An app that owns product data
    #   (book_product: genre, topic, author, format, length) narrows `queryset`,
    #   appends facet dicts ({'key','label','searchable','selected_count',
    #   'options':[{'value','label','count','selected'}]}), extra sorts
    #   ((key, label, order_by_args)) and its chosen values. Nothing answers on a
    #   store without such an app, and the page shows no extra filters. A long facet
    #   may be `lazy` (v0.125.0): its options are the chosen ones only (`count` None),
    #   plus 'more_url' and 'more_label' for a page listing them all. The view gives it
    #   an 'options_url' (the listing with ?facet_panel=<key>), and for that request the
    #   app returns the facet in full; the view answers {'html': its options} as JSON.
    LISTING_FACETS = 'listing.facets'  # filter
    # PRODUCT_CARD_META — filter, value=dict, kwargs: product (ORM row or GraphQL
    #   dict). What a storefront product card shows beyond the product itself; the
    #   book app answers {'genre', 'author', 'formats', 'formats_line'}. Read by
    #   core's {% product_card_meta %} so a theme card never loads an app's tags.
    PRODUCT_CARD_META = 'product.card_meta'  # filter
    # PRODUCT_BRAND — filter, value=str (the brand name, '' when none), kwargs:
    #   product (a catalog Product row). Fired by catalog's
    #   `catalog/brand.py:product_brand`, the one place a product's brand is read:
    #   the product page's structured data and every channel feed. An app that
    #   knows a product's brand answers with it (book_product: the publisher);
    #   with no answer the helper falls back to catalog's `default_brand` setting,
    #   and with neither nothing claims a brand (v0.163.0).
    PRODUCT_BRAND = 'product.brand'  # filter
    # PRODUCT_BREADCRUMB_CATEGORY — filter, value=list of {'name', 'url'} (absolute
    #   urls), kwargs: product (the PDP's catalog Product row, else its GraphQL dict;
    #   None on the product list), category (the catalog Category the default was
    #   built from, or None), request. The crumbs between the catalogue crumb and the
    #   product in a product page's breadcrumb trail, and on /products/?category=. The
    #   storefront's default is the product's primary category and its active
    #   ancestors, root first, each at /category/<slug>/. An app that owns a better
    #   parent page answers with its own (book_product: a book's genre page). The one
    #   list is both the visible trail and the BreadcrumbList.
    PRODUCT_BREADCRUMB_CATEGORY = 'product.breadcrumb_category'  # filter
    # SEARCH_SUGGESTIONS — filter, value=list of groups, kwargs: query (str, two
    #   characters at least), words (its lowercased words). The storefront's search
    #   dropdown (/api/quick-search/) lists products and the shop's own categories and
    #   collections; an app that owns another kind of landing page appends
    #   {'key', 'label', 'items': [{'name', 'url', 'meta'}]}: a few rows that start
    #   with what was typed and have something on them (book_product: genres,
    #   authors). Every value is text, which the theme escapes.
    SEARCH_SUGGESTIONS = 'storefront.search_suggestions'  # filter
    # TRANSLATABLE_CONTENT — filter, value=list of specs, no kwargs. Which content
    #   a shopper reads can be translated, answered by the app that owns each model:
    #   {'key': 'catalog.product', 'model': Product, 'label': 'Products',
    #    'fields': {'name': 'text', 'description': 'html', …},
    #    'queryset': callable → the objects shoppers can see,
    #    'url': callable(obj) → its storefront path,
    #    'applies': optional callable(obj) → False when its text is not all in
    #               `fields` (a CMS page built from sections),
    #    'title_field': optional field naming an object on the Translations page,
    #    'language_field': optional field holding the language the object is
    #               written in ('' = the store's default; a Serbian article),
    #    'with': optional callable(obj) → other registered objects the same page
    #               shows (an experience's product): the page exists only in the
    #               languages all of them are in}.
    #   A field's kind is 'text', 'html', 'lines' (a JSON list of strings) or
    #   'pairs:<a>,<b>' (a JSON list of two-key objects, e.g. 'pairs:q,a').
    #   Read through `core.i18n.services` (`translatable_specs`, `spec_for`,
    #   `content_languages`): a page about a registered object names a language only
    #   when the object has a reviewed translation there of every filled field, and
    #   the localization app lists the work. Fired by core; catalog, cms and
    #   booking_marketplace answer.
    TRANSLATABLE_CONTENT = 'i18n.translatable_content'  # filter
    # STOREFRONT_PRODUCTS — filter. The merchandising-takeover hook: storefront
    #   views fire it at every product placeholder so a merchandising owner
    #   (the dynamics plugin) can control WHAT renders there.
    #   kwargs: surface=str ('home_hero'|'home_featured'|'plp_default'|…),
    #   request=HttpRequest, limit=int. Two modes by ``value``:
    #     value=None        → free selection; subscriber returns list[Product]
    #                         (or None to leave the view's default in place).
    #     value=list[...]   → reorder-only (paginated slices); subscriber
    #                         returns the same items reordered/filtered.
    #   No subscriber / dynamics disabled → value passes through unchanged.
    STOREFRONT_PRODUCTS = 'storefront.products'  # filter
    # CHECKOUT_SHIPPING_RATES — filter, value=None. Checkout asks the shipping
    #   owner for rate options. kwargs: cart=Cart, address=dict, and
    #   for_order=True when an order is being placed. Subscriber (shipping)
    #   returns list[{'id','label','amount','currency'}] ([] = no price now). value left None (plugin off / handler broke) → checkout falls
    #   back to a free 'Standard delivery' rate so the flow never blocks.
    CHECKOUT_SHIPPING_RATES = 'checkout.shipping_rates'  # filter
    # CHECKOUT_GATEWAYS — filter, value=list. The checkout payment-method
    #   picker. Subscriber (payments) returns its enabled gateway dicts
    #   (payments.services.routing.picker_gateways). kwargs: user, ships=bool
    #   (False when a cart line does not ship, which leaves cash on delivery
    #   out). Plugin disabled → [] and the picker renders no gateway choices.
    CHECKOUT_GATEWAYS = 'checkout.gateways'  # filter
    # CHECKOUT_FIELDS — filter, value=list. The extra fields a checkout form asks
    #   for (core/checkout_fields.py): each app appends dicts {'key', 'label',
    #   'kind' ('checkbox'|'text'|'textarea'|'country'), 'required', 'help',
    #   'link_url', 'link_text', 'max_length', 'order', 'default'} for the settings
    #   it has switched on (orders: note, gift message, terms, the buyer's country
    #   for a restricted download; newsletter: opt-in). kwargs: user, cart (may be
    #   None), request (may be None; the cart can be found from its session).
    #   completeOrder keeps only declared keys, refuses a missing required one,
    #   and stores the answers in order.metadata['checkout_fields'], where each
    #   owner acts on them (ORDER_PLACED).
    CHECKOUT_FIELDS = 'checkout.fields'  # filter
    # PRODUCT_SALE_COUNTRIES — filter, value=None, kwargs: product_id=str. Where a
    #   product may be sold: an app answers a ``core.sale_countries.SaleRule``
    #   (rule 'everywhere' | 'only' | 'except', countries = ISO codes) for a product
    #   it restricts (book_product: a book's public-domain countries). No answer =
    #   sold everywhere. Read only through ``core/sale_countries.py``.
    PRODUCT_SALE_COUNTRIES = 'product.sale_countries'  # filter
    # PRODUCT_SOLD_BY_QUOTE — filter, value=False, kwargs: product_id=str. True when the
    #   product is sold by quote only: no price is shown or claimed and no cart takes it
    #   (the quote_requests app answers). Read only through ``core/quote_only.py``.
    PRODUCT_SOLD_BY_QUOTE = 'product.sold_by_quote'  # filter
    # PRODUCTS_SOLD_BY_QUOTE — filter, value=None, no kwargs. Every product sold by quote
    #   at once, for a feed: {'all': bool (every product but services), 'ids': [pk, ...]}.
    #   Read only through ``core.quote_only.without_by_quote``.
    PRODUCTS_SOLD_BY_QUOTE = 'products.sold_by_quote'  # filter
    # QUOTE_PRICES_SHOWN — filter, value=False, no kwargs. True when the store shows the
    #   price it keeps on a product sold by quote, as a guide; the product is still not
    #   sold from a cart (the quote_requests app answers from its ``show_prices`` setting).
    #   Read only through ``core/quote_only.py``.
    QUOTE_PRICES_SHOWN = 'quote.prices_shown'  # filter
    # SHIPPING_LABEL_RATE — filter, value=dict (the carrier rate shipping chose
    #   by its ``label_rate`` setting), kwargs: rates=list (every rate the
    #   carrier offered, in its own shape), provider=str ('shippo' |
    #   'easypost'), order=Order. An app may answer with another rate from
    #   ``rates``; anything not in the list is ignored.
    SHIPPING_LABEL_RATE = 'shipping.label_rate'  # filter
    # SEARCH_RANKED_IDS — filter, value=list. Semantic/hybrid ranking for
    #   storefront search. kwargs: query=str, limit=int. Subscriber
    #   (ai_assistant) returns ranked product pks; empty/absent → storefront
    #   falls through to its SKU/metafield backstop.
    SEARCH_RANKED_IDS = 'storefront.search_ranked_ids'  # filter
    # PRODUCT_SEARCH_TEXT — filter, value=list[str]. More words a product is found
    #   by (weight B, beside its short description), from the app that owns them:
    #   the book app adds author, contributors, publisher and series. kwargs:
    #   product=Product. catalog.search.fulltext stores them on every refresh (R16).
    PRODUCT_SEARCH_TEXT = 'catalog.product_search_text'  # filter
    # SIMILAR_PRODUCTS — filter, value=list[Product]. 'You might also like'
    #   candidates for the PDP. kwargs: product=Product, limit=int.
    #   Subscriber (ai_assistant) returns content-similar products; absent →
    #   the PDP section self-hides.
    SIMILAR_PRODUCTS = 'storefront.similar_products'  # filter
    # CUSTOMER_DATA_EXPORT — filter, value=dict {filename: data}. The GDPR
    #   Art. 15 export: customers seeds account.json/addresses.json, then each
    #   plugin folds ITS OWN file(s) (orders.json, reviews.json, loyalty.json,
    #   …) into the dict. kwargs: customer=Customer. A disabled plugin's file
    #   simply never appears — the bus gates on active state.
    CUSTOMER_DATA_EXPORT = 'customer.data_export'  # filter
    # CUSTOMER_ANONYMISE — fire, kwargs: customer=Customer, sentinel_email=str.
    #   The GDPR Art. 17 erasure: each plugin scrubs/deletes ITS OWN rows for
    #   the customer (orders scrub PII but keep totals for fiscal hold,
    #   wishlist deletes, payments drops stored methods, …). customers then
    #   anonymises the Customer row itself. Handlers must be idempotent, and a
    #   handler that cannot finish raises: the whole erasure is rolled back and
    #   the person is told, never told it was done. Match rows with
    #   core.privacy.theirs (an address counts only once it is confirmed).
    CUSTOMER_ANONYMISE = 'customer.anonymise'  # fire
    # CUSTOMER_ERASURE_BLOCKERS — filter, value=[] of short clauses, kwargs: customer.
    #   What the store still owes the person that needs their details (a parcel to
    #   send, a booking to come). Shown to them instead of erasing.
    CUSTOMER_ERASURE_BLOCKERS = 'customer.erasure_blockers'  # filter
    CART_CALCULATE_TOTAL = 'cart.calculate_total'  # DEPRECATED — use CART_CALCULATE_BREAKDOWN
    ACCOUNT_SUMMARY_FIELDS = 'account.summary_fields'  # filter
    # DIGITAL_DELIVERY_FILE — filter, value=FieldFile|None, kwargs: order_item,
    #   variant (ProductVariant or None), product. The file a digital order line
    #   delivers: digital_products passes the variant's file, else the product's
    #   (never to an audiobook edition, which must not deliver the book's PDF), and
    #   an app whose edition keeps its file elsewhere answers for its own variants
    #   (audiobooks returns the narration). The library page, the emailed links and
    #   the file view all read it, so a disabled app's edition delivers nothing.
    DIGITAL_DELIVERY_FILE = 'digital.delivery_file'  # filter
    # ORDER_LINE_DELIVERY — filter, value=None, kwargs: order_item, surface. How one
    #   order line reaches its buyer when nothing is shipped, for the order pages
    #   ({% order_line_delivery %}): a dict with state ('ready' | 'waiting' |
    #   'preparing'), state_label, kind ('audio' | 'file'), file_url and listen_url.
    #   digital_products answers for digital lines; None for goods that ship. On the
    #   thank-you page surface is 'receipt' and the answer carries no file_url or
    #   listen_url, only where the buyer finds the file: a download is taken from
    #   the emailed link or the account's Library (owner, 2026-11-14).
    ORDER_LINE_DELIVERY = 'order.line_delivery'  # filter
    CUSTOMER_DETAIL_PANELS = 'customer.detail_panels'  # filter
    # CONTACTS_LEADS — filter, value=None, kwargs: search (str), request. The
    #   dashboard's Contacts list shows accounts; its Leads tab asks here for the
    #   people the store has an address for and no account (newsletter signups,
    #   contact forms, chats). The app that keeps them answers
    #   {'queryset': QuerySet with `email` and `created_at`, 'row': callable(obj)
    #   -> {'email', 'name', 'source_display', 'status', 'status_display',
    #   'created_at'}}, already narrowed to `search` and to what the viewer may
    #   read. No answer: the tab lists accounts whose source is `lead_form`, as
    #   before. Fired by admin_dashboard's customers_list; crm answers.
    CONTACTS_LEADS = 'contacts.leads'  # filter
    # ORDER_DETAIL_PANELS — filter, value=list[dict], kwargs: order=Order,
    #   request=HttpRequest. The CUSTOMER_DETAIL_PANELS contract on the dashboard
    #   order page: an app appends {'label': str, 'html': SafeString,
    #   'priority': int} and returns the list (payments: the fraud check).
    ORDER_DETAIL_PANELS = 'order.detail_panels'  # filter
    # PRODUCT_FORM_CARDS — filter, value=list[dict], kwargs: product=Product.
    #   A plugin appends {'template': '<path>', 'context': {...}, 'order': int}
    #   to contribute a card into the dashboard product-edit form WITHOUT
    #   admin_dashboard knowing about it (the modular alternative to hardcoding
    #   book/bookvault cards). The view renders each template with the product.
    PRODUCT_FORM_CARDS = 'product.form_cards'  # filter
    # PRODUCT_FORM_SAVED — fire, kwargs: product=Product, post=QueryDict,
    #   files=MultiValueDict, user=the staff member who saved, request (for a
    #   message to the merchant, e.g. a file the card refused). Fired after a
    #   product is saved in the dashboard so a plugin can persist its own
    #   product-form fields (its card's inputs).
    PRODUCT_FORM_SAVED = 'product.form_saved'  # fire
    # PRODUCT_LIST_COLUMNS — filter, value=list[dict], kwargs:
    #   products=list[Product], request=HttpRequest. A plugin appends
    #   {'label': str, 'cell_template': '<path>', 'order': int, optional 'key'
    #   (what the list's Columns menu remembers it by; the label slugified when
    #   absent), 'default' (True: shown before the browser's owner has chosen
    #   columns) and 'bulk_action': {'label', 'url', 'field', 'icon'}} to add a
    #   column to the dashboard product list without admin_dashboard importing
    #   it (ADR 0023 — the disable-safe replacement for the hardcoded bookvault
    #   column). The subscriber may annotate `products` in place for its cell
    #   template to read; the view renders one cell per product with the
    #   product alone in the context (no request).
    PRODUCT_LIST_COLUMNS = 'product.list_columns'  # filter
    # PRODUCT_STOCK_SUMMARY — filter, value=dict, kwargs: product_ids=list.
    #   Fired by a surface that shows stock for products it does not own (the
    #   marketplace's vendor portal). The inventory app answers with
    #   {str(product_id): {'available': int, 'low': bool, 'out': bool}} for
    #   every product whose stock it tracks. A product with no stock records is
    #   untracked and left out — never reported as zero. With inventory off
    #   nothing answers, the value stays {} and the surface shows no stock.
    PRODUCT_STOCK_SUMMARY = 'product.stock_summary'  # filter
    # VARIANT_STOCK_SUMMARY — filter, value=dict, kwargs: variant_ids=list.
    #   Fired by a flow that adds an order line the shopper did not pick
    #   (promotions' free gift) and must not let the order's stock reservation
    #   refuse the whole order. The inventory app answers {str(variant_id): int}:
    #   the units the reservation could take from active warehouses. A variant
    #   with no stock row is untracked (the reservation skips it) and left out,
    #   never reported as zero. With inventory off the value stays {}.
    VARIANT_STOCK_SUMMARY = 'variant.stock_summary'  # filter
    # CATEGORY_FORM_CARDS / COLLECTION_FORM_CARDS / PAGE_FORM_CARDS — filters,
    #   value=list[dict], kwargs: category= / collection= / page= (the object, or
    #   None while creating). CATEGORY_FORM_SAVED / COLLECTION_FORM_SAVED /
    #   PAGE_FORM_SAVED — fires, kwargs: the same object plus post=QueryDict,
    #   files=MultiValueDict, user=the staff member who saved.
    #
    #   The PRODUCT_FORM_CARDS pair, generalised to the other entities a
    #   merchant edits. Same contract ({'template', 'context', 'order'}), same
    #   reason: an app that wants a card on the category form must not be
    #   imported by admin_dashboard, and the card must vanish when the app is
    #   disabled. seo subscribes to all four with one universal SEO panel, which
    #   is what finally makes per-entity SEO the *same* editor everywhere
    #   instead of a bespoke block per content type.
    #
    #   Fired by admin_dashboard (categories, collections) and cms (pages) —
    #   a shell fires, an owner answers. A form that renders no cards must still
    #   save: a POST without a card's fields is a no-op for that subscriber (see
    #   the `seo_present` marker convention in seo/services/panel.py, which stops
    #   a card-less POST from wiping the entity's stored SEO).
    CATEGORY_FORM_CARDS = 'category.form_cards'  # filter
    CATEGORY_FORM_SAVED = 'category.form_saved'  # fire
    COLLECTION_FORM_CARDS = 'collection.form_cards'  # filter
    COLLECTION_FORM_SAVED = 'collection.form_saved'  # fire
    PAGE_FORM_CARDS = 'page.form_cards'  # filter
    PAGE_FORM_SAVED = 'page.form_saved'  # fire
    # EMAIL_TEMPLATE_OVERRIDE — filter, value=(subject, text, html) tuple
    #   starting as (None, None, None), kwargs: key=str, ctx=dict. Lets a
    #   plugin supply merchant-edited copy for a transactional email
    #   (core.emails falls back to the filesystem template when every
    #   element stays None). cms subscribes with its EmailTemplate rows;
    #   first subscriber to fill the tuple wins.
    EMAIL_TEMPLATE_OVERRIDE = 'email.template_override'  # filter
    # EMAIL_DELIVERED — fire, kwargs: tag=str, reached_inbox=bool. Fired by
    #   core.emails.tasks.deliver_email once a message its sender tagged
    #   (send_templated_email(tag=...)) was handed to the transport; never for an
    #   untagged one, a failed send or one dropped before it was queued.
    #   ``reached_inbox`` is False when the store has no SMTP and the message went
    #   to the log (core.email.real_transport). returns_portal stamps a
    #   withdrawal's acknowledgement from it.
    EMAIL_DELIVERED = 'email.delivered'  # fire
    # ORDER_EMAIL_LINKS — filter, value=list of {'label': str, 'url': str},
    #   kwargs: order=Order, key=str (the email: 'order_placed'). Links an app
    #   adds under an order email's own (returns_portal: "Withdraw from contract
    #   here" while its withdrawal function is on). core.emails renders them as
    #   ``order_links``; an absolute URL, built from the site's base URL.
    ORDER_EMAIL_LINKS = 'order.email_links'  # filter
    # RETURN_RESOLUTION — filter, value=None, kwargs: return_request=ReturnRequest.
    #   What the customer chose for a return (C4, v0.188.0): returns_portal answers
    #   {'outcome': 'refund'|'store_credit'|'exchange', 'exchange': [ExchangeLine],
    #   'fee': Money, 'fees': {outcome: Money}, 'label': str}, or leaves None (no
    #   choice recorded, or the app
    #   off). The dashboard's return page reads it to preselect how the return
    #   closes, so it never imports returns_portal.
    RETURN_RESOLUTION = 'return.resolution'  # filter
    # STOREFRONT_PAGE_INTRO — filter, value=dict {'body': '', 'meta_description':
    #   ''}, kwargs: page=str (a stable key: 'products' | 'vendors' | 'journal').
    #   Supplies merchant-edited intro copy + meta for the built-in storefront
    #   LISTING pages, which own no model of their own (unlike a Category or a
    #   BookTaxonomyRoot) and so had their prose hardcoded in the theme with no
    #   way to edit it. cms subscribes with its Block rows (key
    #   '<page>_intro'); the view falls back to the theme's static copy while
    #   every element stays empty. Storefront fires it rather than importing
    #   cms, so a disabled cms degrades to the fallback instead of 500ing.
    STOREFRONT_PAGE_INTRO = 'storefront.page_intro'  # filter
    # STOREFRONT_VENDOR_SECTIONS — filter, value=list[dict], kwargs:
    #   vendor=catalog.Vendor, request=HttpRequest. What a vendor offers besides
    #   catalog Products, for its public page (/vendor/<slug>/). Each subscriber
    #   appends {'key': str, 'title': str, 'template': '<path>', 'context':
    #   dict, 'count': int, 'order': int}; the view renders the sections in
    #   order and adds their counts to the page's total. Without it every host
    #   on the travel store — whose experiences and stays live in
    #   booking_marketplace — read "0 listings", and 171 of those pages sat in
    #   the sitemap as soft 404s. Fired by storefront, answered by the owner.
    STOREFRONT_VENDOR_SECTIONS = 'storefront.vendor_sections'  # filter
    # VENDOR_LISTING_COUNTS — filter, value=dict {str(vendor_pk): int}, no
    #   kwargs. Public listings per active vendor, seeded with the vendor's
    #   active catalog Products by `catalog.vendors.listing_counts()`; an app
    #   whose listings are not Products adds its own. Read by the vendor
    #   directory and the sitemap. A count contributed here MUST be what the
    #   contributor renders through STOREFRONT_VENDOR_SECTIONS: a vendor that is
    #   counted but shown empty is the soft 404 this exists to prevent.
    VENDOR_LISTING_COUNTS = 'catalog.vendor_listing_counts'  # filter
    # STOREFRONT_SEARCH_PATH — filter, value=str (default '/products/'),
    #   kwargs: request=HttpRequest|None. Where a keyword search lands. The
    #   storefront's /search/?q= and the OpenSearch description both go through
    #   it; an app whose inventory is not the catalogue (booking_marketplace:
    #   /bookings/) answers, so the travel store stops sending every search to
    #   an empty product grid.
    STOREFRONT_SEARCH_PATH = 'storefront.search_path'  # filter
    # CMS_PAGE_PATH — filter, value=str (the default '/p/<slug>/'), kwargs:
    #   page=cms.Page. Lets the app that renders a CMS page at a route of its
    #   own claim it, so the page has ONE url: storefront shows the 'shipping'
    #   and 'returns' pages at /shipping/ and /returns/, cms 301s /p/<slug>/ to
    #   the claimed path, and the sitemap lists only that one. A path, never a
    #   full URL; first subscriber to change the value wins by convention.
    CMS_PAGE_PATH = 'cms.page_path'  # filter
    # ACTIVITY_FEED — filter, value=list[dict], kwargs: limit=int. The
    #   dashboard-home activity feed. Each plugin subscriber appends ITS OWN
    #   recent-event dicts — {'kind': str, 'icon': str, 'label': str,
    #   'hint': str, 'url': str, 'when': datetime, 'capability': str} — and
    #   returns the list. `capability` is what reading it takes; an entry that
    #   names none is shown only to whoever holds system.read (KPIs too).
    #   admin_dashboard merges, sorts newest-first, and caps at `limit`.
    #   The modular alternative to home.py importing sibling-plugin models
    #   for its reviews / loyalty / newsletter tiles. Fail-soft: the hook
    #   bus isolates a broken handler so one bad source can't break home.
    ACTIVITY_FEED = 'dashboard.activity_feed'  # filter
    # DASHBOARD_KPIS — filter, value=list[dict] ({label, value, delta,
    #   trend, icon, series, capability}), kwargs: date_range (duck-typed: .start,
    #   .end, .prev_start, .prev_end). The dashboard-home KPI row. Each
    #   plugin appends ITS OWN metric dicts; subscriber priority orders
    #   the tiles; `url` is the report a tile opens. orders (sales/orders/AOV)
    #   and analytics (visits) subscribe.
    DASHBOARD_KPIS = 'dashboard.kpis'  # filter
    # DASHBOARD_TODAY — filter, value=list[dict], no kwargs. What waits for the
    #   merchant (core/today.py): each app appends `today.item(key, label, count, url,
    #   capability=, tone=, hint=, icon=, action=)` for ITS OWN rows, and nothing while
    #   none wait; `url` is the list that shows exactly what was counted, and `action`
    #   the button of a row that is the day's main job ("Ship orders"). The home page
    #   draws the count and not the icon, which Linda still hands on. The home page and
    #   Linda's store.today read it. orders, inventory, crm, reviews, quote_requests,
    #   booking_marketplace, shipping and webhooks_ui answer.
    DASHBOARD_TODAY = 'dashboard.today'  # filter
    # STAFF_ALERT — fire, kwargs: kind, title, body, url, subject (all str).
    #   Something failed that a person at the store has to act on. Send it with
    #   core.staff_alerts.tell_staff (after commit, secrets removed), never directly;
    #   notifications_center puts it in the bell and the daily summary. It never
    #   leaves the store: no webhook and no outbox row.
    STAFF_ALERT = 'staff.alert'  # fire
    # DASHBOARD_HOME_PANELS — filter, value=dict of home-template context
    #   keys, kwargs: date_range. Each plugin folds ITS OWN panel data —
    #   orders: recent_orders and sales_days (the bars of the chosen days, drawn
    #   under the first DASHBOARD_KPIS number); ai_assistant: pulse + the
    #   provider half of ai_summary; agent_core: the run-count half.
    #   ai_summary is merged via setdefault so either AI plugin can be
    #   disabled independently. A missing key renders an empty panel.
    DASHBOARD_HOME_PANELS = 'dashboard.home_panels'  # filter
    # DASHBOARD_SETUP_STEPS — filter, value=list[dict] ({key, label,
    #   hint, url, done}). The first-run merchant checklist; catalog,
    #   orders and ai_assistant contribute their step (the email step
    #   stays in home.py — it reads core settings, no plugin owns it).
    DASHBOARD_SETUP_STEPS = 'dashboard.setup_steps'  # filter
    # DASHBOARD_USER_MENU — filter, value=list[dict] ({label, url, icon, badge,
    #   order, attrs}), kwargs: request. Items in the dashboard's top-right
    #   account dropdown. A plugin that wants a place there appends ITS OWN
    #   entry instead of the shell hardcoding a link to it; `order` sorts,
    #   `attrs` is a dict of extra HTML attributes (e.g. a data-* hook the
    #   plugin's own script binds to). `badge` is a short pill after the label
    #   (release_notes shows the running version). Fired by admin_dashboard's
    #   context processor; feedback and release_notes subscribe.
    DASHBOARD_USER_MENU = 'dashboard.user_menu'  # filter
    # DASHBOARD_CREATE — filter, value=list[dict] ({label, url, icon, order,
    #   capability, modal}), kwargs: request. The top bar's New menu: what a store
    #   makes most days (an order, a product, a discount code, a page), each from the
    #   app whose page it opens, so an entry leaves with its app. `modal` opens a
    #   short form over the page ('follow' goes on to the saved record). Rarer
    #   "New …" pages stay in the search box (`dashboard_search.create`).
    DASHBOARD_CREATE = 'dashboard.create'  # filter
    # DASHBOARD_BODY_END — filter, value=list[str] of template paths,
    #   kwargs: request. Rendered at the end of the dashboard <body> — the
    #   shell's equivalent of the storefront's `global_below_body` slot, and
    #   the only way an app can ship a dialog/overlay into every dashboard
    #   page without the shell importing it. feedback subscribes (its modal).
    DASHBOARD_BODY_END = 'dashboard.body_end'  # filter
    # DASHBOARD_PAGE_HELP — filter, value=None, kwargs: app (the name of the app
    #   the page belongs to, '' for a page of the shell's own), request. The Help
    #   link a dashboard page carries at its top right, and each Apps catalogue
    #   card: answer {'url', 'label', 'title'}; no answer means no link, so the
    #   links leave with the help app. Fired by admin_dashboard's
    #   `dashboard_page_help` tag and the catalogue; release_notes answers.
    DASHBOARD_PAGE_HELP = 'dashboard.page_help'  # filter
    # DASHBOARD_SEARCH — filter, value=list of hits, kwargs: query (str, two
    #   characters at least), words (its words, folded), user. The dashboard's
    #   search box (/dashboard/palette/search/) lists pages, apps, settings fields
    #   and emails itself; every app appends the records it owns, built with
    #   `plugins.dashboard_search.hit()` ({'section', 'kind', 'label', 'hint', 'url',
    #   'icon', 'capability', 'score'}). The shell drops a hit whose capability the
    #   user lacks, ranks and caps. Every value is text, which the palette escapes.
    DASHBOARD_SEARCH = 'dashboard.search'  # filter
    # CHANNELS_OVERVIEW — filter, value=list[dict], no kwargs. The unified
    #   sales-channels dashboard (channels plugin). Each commerce-channel
    #   plugin (google_shopping, meta_commerce, tiktok_commerce, …) appends
    #   ITS OWN status row — {'name': str, 'label': str, 'icon': str,
    #   'connected': bool, 'pixel': 'on'|'off'|None, 'has_feed': bool,
    #   'feed_url': str|None, 'eligible': int|None, 'total': int|None,
    #   'coverage_pct': float|None, 'dashboard_url': str} — using only cheap
    #   local config/coverage reads (no live API calls). A disabled channel's
    #   row simply never appears. Fail-soft: the hook bus isolates a broken
    #   handler so one channel can't break the overview.
    CHANNELS_OVERVIEW = 'channels.overview'  # filter
    # ANALYTICS_AD_SPEND — filter, value=list[dict], no kwargs. The channels app
    #   answers it, from its daily CHANNELS_METRICS cache (no live API calls), with
    #   one row per ad channel that has spent: {'channel': 'google'|'meta'|'tiktok'|
    #   'pinterest'|'microsoft'|'amazon'|'reddit'|'snapchat', 'spend': number,
    #   'conversions': number|None, 'platform_revenue': number|None, 'days': 30}.
    #   Channel plugins do not answer it themselves: analytics keeps one snapshot
    #   per (day, channel), so a second answer for the same channel would silently
    #   overwrite the first. Analytics snapshots the rows into AdSpendSnapshot.
    ANALYTICS_AD_SPEND = 'analytics.collect_ad_spend'  # filter
    # CHANNELS_METRICS — filter, value=list[dict], no kwargs. EXPENSIVE: each
    #   channel plugin appends ITS OWN 30-day ads totals — {'name': str,
    #   'spend': float|None, 'clicks': float|None, 'conversions': float|None,
    #   'revenue': float|None, 'roas': float|None} — by calling its live ads
    #   report (or reading its already-cached async report). Because of the
    #   live API calls this filter is run ONLY by the channels.refresh_metrics
    #   daily task (which caches the result under channels:metrics:v1); the
    #   overview PAGE never triggers it. Fail-soft per channel.
    CHANNELS_METRICS = 'channels.metrics'  # filter
    # BRAIN_SIGNALS — filter, value=dict (the Morpheus Brain signal snapshot),
    #   no kwargs. The kernel aggregator (core/brain/signals.py) seeds the
    #   core-owned sections (plugin health, error-log + code-quality signals,
    #   the setup checklist) and fires this filter so each plugin merges ITS
    #   OWN read-only slice: seo → content.{low_seo,seo_avg,…,notfound} +
    #   storefront.{cwv,seo_flags}; catalog → content.catalog; ai_assistant →
    #   improvements.insights; morpheus_brain → reports. Handlers mutate/merge
    #   into value and return it (order-independent — the slices are disjoint).
    #   A disabled contributor's slice simply never appears (bus skips inactive
    #   owners), so its Brain panel vanishes. Keeps core importing no plugin
    #   model — the inverse of the old hard-coded imports (ADR 0017).
    BRAIN_SIGNALS = 'brain.signals'  # filter
    # AGENT_SYSTEM_PROMPT — filter, value=str (the assembled base system prompt
    #   for an agent/Linda), no kwargs. Fired as the LAST assembly step in
    #   core/agents/base.py:get_system_prompt and core/assistant/prompts.py:
    #   build_system_prompt. Subscribers may PREPEND a prefix (e.g. ai_content's
    #   brand voice — returns with_brand_voice(value)) and must return the full
    #   prompt string. Replaces the old core→ai_content import + try/except:
    #   the bus already isolates handler errors and skips inactive owners, so a
    #   disabled ai_content yields the plain prompt (ADR 0017 inversion).
    AGENT_SYSTEM_PROMPT = 'agent.system_prompt'  # filter

    # AI_USAGE_TODAY — filter, value=list of {'model', 'pt', 'ct'} (model name,
    #   prompt tokens, completion tokens), kwargs: since (start of today). Fired by
    #   core/agents/guardrails.py:daily_spend_usd so an app's own model calls count
    #   toward the merchant's daily spend cap. ai_assistant reports its provider
    #   gateway's calls (its AIInteraction rows); core never imports the app.
    AI_USAGE_TODAY = 'ai.usage_today'  # filter
    # EMBEDDINGS_API_KEY — filter, value=the OpenAI key from the environment ('' for
    #   none). Fired by core/embeddings.py before each embedding. ai_assistant
    #   answers with the key saved under Settings → AI, only while its
    #   `embeddings_use_store_key` setting is on; core never imports the app.
    EMBEDDINGS_API_KEY = 'embeddings.api_key'  # filter
    # AI_CONTENT_WRITTEN — fire, kwargs: instance (the model row whose text an AI
    #   wrote), fields (list of field names), source ('linda' | 'worker' |
    #   'editor' | 'bulk'). Fired through core/agents/provenance.py:mark_ai_written
    #   by every path where a model writes text the shop publishes (Art. 50 of the
    #   EU AI Act asks for that text to be marked). ai_content stores the marks and
    #   publishes them; while it is off nothing is recorded.
    AI_CONTENT_WRITTEN = 'ai.content_written'  # fire
    # AI_ACT_REPORT — filter, value=dict (the report agent_core/compliance.py
    #   built), kwargs: since, until. An app adds its own section of evidence for
    #   the window (ai_content: the text marked as written with AI) and returns
    #   the dict.
    AI_ACT_REPORT = 'ai.act_report'  # filter

    # CONSENT_DECISION — filter, value=None, kwargs: request (HttpRequest or None).
    #   The consent app answers {'managed', 'analytics', 'marketing'} for that
    #   visitor; request=None means no visitor, so nothing is granted. Nothing
    #   answers while the app is off, which core/consent.py reads as "this store
    #   does not manage consent" — the same as the templates' `consent` context.
    CONSENT_DECISION = 'consent.decision'  # filter
    # CONSENT_MARKETING_CUSTOMERS — filter, value=None, no kwargs. The consent app
    #   answers the set of customer ids whose latest decision allows marketing
    #   (audience uploads read it through core.consent.marketing_customer_ids).
    CONSENT_MARKETING_CUSTOMERS = 'consent.marketing_customers'  # filter
    # CUSTOMER_SEGMENT_EMAILS — filter, value=None, kwargs: segment (an RFM key:
    #   champions, loyal, potential, new, at_risk, lost). The customers app answers
    #   the set of lower-cased emails of the customers in that segment (an unknown
    #   key answers an empty set). The newsletter narrows a campaign's confirmed
    #   list with it; nothing answering means segments cannot be used.
    CUSTOMER_SEGMENT_EMAILS = 'customer.segment_emails'  # filter
    # MARKETING_EMAIL_RECIPIENT — filter, value=None, kwargs: email. The newsletter
    #   answers ``{'headers': {...}, 'unsubscribe_url': str}`` (the RFC 8058 pair and
    #   the visible link) when the address is a confirmed subscriber, and passes
    #   ``value`` through otherwise. A marketing email outside a campaign (the
    #   workflows "Email customer" action) is sent only on an answer.
    MARKETING_EMAIL_RECIPIENT = 'marketing.email_recipient'  # filter
    # WEBHOOK_DELIVER — filter, value=False, kwargs: endpoint (core.WebhookEndpoint),
    #   event_name, payload (JSON-safe dict). Core asks once per subscribed endpoint,
    #   after commit; an app that takes the delivery (webhooks_ui: log, retries,
    #   replay) returns True and core does not post. Nothing answers → core posts.
    WEBHOOK_DELIVER = 'webhook.deliver'  # filter

    # AUTHZ_CAPABILITY_CHECK — filter, value=None|bool ("has anyone answered?"),
    #   kwargs: user, capability (e.g. 'orders.refund'), channel. Fired by
    #   core/authz.py:has_capability, which is the ONE question every sensitive
    #   surface asks. The rbac app subscribes and answers True/False from the
    #   user's role bindings; `value` stays None when no authority is installed,
    #   and core then falls back to `is_staff` — the pre-RBAC behaviour.
    #   Deliberately fail-OPEN on absence: an authorization layer that failed
    #   closed when its own answerer is missing would lock every merchant out of
    #   their dashboard on a single hiccup. Denial is opt-in via the rbac
    #   `enforcement_mode` setting (off | log | enforce; default log = record
    #   what WOULD be denied, deny nothing), never an accident. This is the same
    #   core-fires/plugin-answers inversion as PRODUCT_CALCULATE_PRICE and
    #   AGENT_SYSTEM_PROMPT — a direct dashboard→rbac import would be exactly
    #   the plugin→plugin coupling the boundary ratchet blocks.
    AUTHZ_CAPABILITY_CHECK = 'authz.capability_check'  # filter

    # KNOWLEDGE_SOURCES — filter, value=list (accumulates knowledge documents
    #   for Linda's RAG index). Each subscriber APPENDS dicts of the shape
    #   {source: str, ref: str, title: str, text: str} for the unstructured
    #   knowledge it owns (docs, help articles, policies, product long-copy) and
    #   returns the list. The ai_assistant plugin ingests + embeds the result;
    #   a disabled contributor's slice simply never appears (bus skips inactive
    #   owners). Structured data (orders/inventory) stays on live tool-calls —
    #   this is only for text Linda can't otherwise see. See
    #   docs/plans/rag-knowledge-base.md.
    KNOWLEDGE_SOURCES = 'knowledge.sources'  # filter

    # AI_SURFACE_DISCLOSURE — filter, value=str (the disclosure text shown on a
    #   customer-facing conversational AI surface), kwargs: surface=str (which
    #   surface asked, e.g. 'ai_stylist'). EU AI Act Art. 50(1): a system that
    #   interacts with a natural person must disclose it is an AI. The DEFAULT
    #   text is a legal FLOOR baked into the core `{% ai_disclosure %}` tag
    #   (core/templatetags/morph.py) — it can't be a togglable plugin, so it
    #   never disappears when a plugin is disabled. Subscribers (gdpr) may
    #   REPLACE the wording with merchant-configured copy and return the string;
    #   a disabled subscriber falls back to the core default (bus skips inactive
    #   owners). The disclosure ships INSIDE each conversational surface's own
    #   template, so disabling that surface plugin removes chat + label together.
    AI_SURFACE_DISCLOSURE = 'ai.surface_disclosure'  # filter

    # AGENT_READINESS_SECTIONS — filter, value=list[dict], no kwargs. Builds the
    #   body of /agents.md (the agent-onboarding manifest, served by seo's
    #   crawler-files). Each subscriber APPENDS its own section dict —
    #   {'heading': str, 'body': str (markdown), 'priority': int} — for the
    #   agent-facing surface IT owns: agent_mcp appends the MCP/UCP/well-known
    #   endpoints + auth (priority 10); shipping/returns/orders are natural
    #   future contributors (their policy summaries). seo seeds the store header
    #   + discovery links (its own llms.txt/sitemap/feed) before firing, and
    #   renders sections sorted by priority. A disabled contributor's section
    #   simply never appears (the bus skips inactive owners) — so /agents.md
    #   only ever advertises surfaces that actually exist. Mirrors the
    #   DASHBOARD_KPIS list-accumulator shape.
    AGENT_READINESS_SECTIONS = 'agent.readiness_sections'  # filter
    # STORE_FACTS — filter, value=list[dict], no kwargs. The store's facts for agents
    #   (core/store_facts.py): each owner appends {'key', 'label', 'value'} from its own
    #   settings, and nothing while its source is empty. Read by llms.txt, agents.md
    #   and Linda's store.facts.
    STORE_FACTS = 'store.facts'  # filter

    # SITEMAP_URLS — filter, value=list[dict], no kwargs. The seo plugin's
    #   sitemap renderer builds its own native URL list (catalog, CMS pages,
    #   book facets, …) then fires this filter so any OTHER plugin can fold
    #   in URLs it owns — {'loc': str (absolute, required), 'lastmod':
    #   date|datetime|None, 'changefreq': str, 'priority': float|str,
    #   'images': [str] (optional, v0.163.0)} — without seo importing that
    #   plugin's models. Each subscriber appends its own dicts and returns the
    #   list; seo dedupes by `loc` (first wins) and normalises lastmod/priority
    #   to strings at the merge point. `images` are the page's pictures for the
    #   image sitemap: seo keeps at most six absolute public addresses and drops
    #   any file under a private media prefix (`digital/`). `lastmod` is when
    #   the row last changed, or None when its owner cannot say. A disabled
    #   plugin's URLs simply never appear (bus skips inactive owners).
    SITEMAP_URLS = 'seo.sitemap_urls'  # filter

    # AI_FEED_ITEMS — filter, value=list[dict], no kwargs. The AI-shopping
    #   feed (/ai/products.json) is built from catalog Products; this filter
    #   lets a plugin whose inventory is NOT a catalog Product fold its own
    #   schema.org objects in, so seo never imports a sibling (the same
    #   arrangement as SITEMAP_URLS). Each entry is a bare schema.org item
    #   (e.g. {'@type': 'Product'|'TouristAttraction'|'Hotel', 'name': …,
    #   'url': absolute, 'offers': {…}}); seo wraps it in the ListItem and
    #   assigns `position`, so subscribers never manage numbering.
    #   Contributed items are concatenated AFTER the catalog rows and share
    #   the same offset/limit window, so `numberOfItems` and `nextPage` stay
    #   truthful across the combined sequence. A disabled plugin's items
    #   simply never appear (the bus skips inactive owners). Without it a
    #   store whose inventory is not a Product advertises an empty catalog
    #   to every AI crawler.
    AI_FEED_ITEMS = 'seo.ai_feed_items'  # filter

    # ── Catalog (fire) ────────────────────────────────────────────────────
    # PRODUCT_VIEWED    — kwargs: product=Product, customer=User|None,
    #                     request=HttpRequest. Fires from the storefront PDP and
    #                     booking_marketplace's experience page, before the page
    #                     shows a translation (the product as stored).
    # PRODUCT_CREATED   — kwargs: product=Product.
    # PRODUCT_UPDATED   — kwargs: product=Product.
    # PRODUCT_DUPLICATED — kwargs: source=Product, product=Product (the copy).
    #                     Fires once the copy is stored, from catalog/duplicate.py:
    #                     an app copies what it keeps about the product.
    # CATEGORY_UPDATED  — kwargs: category=Category.
    # COLLECTION_UPDATED — kwargs: collection=Collection. Was a free string
    #                     ('collection.updated') declared module-locally in
    #                     catalog/signals.py with subscribers wired to the
    #                     literal; promoted to a constant so both ends name the
    #                     same thing. The wire name is unchanged.
    PRODUCT_VIEWED = 'product.viewed'
    PRODUCT_CREATED = 'product.created'
    PRODUCT_UPDATED = 'product.updated'
    PRODUCT_DUPLICATED = 'product.duplicated'
    CATEGORY_UPDATED = 'category.updated'
    COLLECTION_UPDATED = 'collection.updated'

    # ── Storefront head / SEO (filters) ───────────────────────────────────
    # The document head is DATA, not markup pasted into a theme. Core fires;
    # the seo app answers (ADR 0017 — core knows the shape, not the rules).
    #
    # STOREFRONT_HEAD — filter, value=core.head.HeadDocument, kwargs:
    #   request=HttpRequest|None, context=dict|None (the flattened template
    #   context, when rendered from `{% storefront_head %}`). Core seeds the
    #   document with the shell's fallback title/description; subscribers add or
    #   REPLACE keyed entries (canonical, robots, Open Graph, Twitter, hreflang,
    #   pagination, verification metas, feed links, the JSON-LD @graph). Because
    #   entries are keyed, a subscriber overriding the shell's title replaces it
    #   instead of emitting a second `<title>`. No subscriber (seo disabled) →
    #   the seeded document renders on its own, so the storefront degrades to a
    #   plain-but-valid head rather than a broken one.
    STOREFRONT_HEAD = 'storefront.head'  # filter
    # STOREFRONT_STAFF_BAR — filter, value=list[dict], kwargs: request, context
    #   (the flattened page context), obj (the model the page is about, or None),
    #   head (the page's HeadDocument, or None). Fired by `{% staff_bar_items %}`
    #   in each theme's staff bar, only for a signed-in staff member. An item is
    #   {'kind': 'edit', 'label', 'url'} (the app that owns obj's editor answers,
    #   and only while no item of that kind is in the list) or {'kind': 'menu',
    #   'label', 'status': 'good'|'issues', 'summary', 'checks': [{'ok': bool,
    #   'text'}], 'links': [{'label', 'url'}]} (seo: is this page's SEO good).
    STOREFRONT_STAFF_BAR = 'storefront.staff_bar'  # filter
    # SEO_RESOLVE_PAGE — filter, value=SeoPage|None, kwargs: request, context.
    #   "What page is this?" — the first subscriber to return a non-None value
    #   wins (handlers MUST return the incoming value untouched when it is
    #   already set). Lets an app that owns a URL shape (book_product's author
    #   and taxonomy landings, cms pages, marketplace vendor pages) tell the SEO
    #   layer which object a URL is about, without seo importing it.
    SEO_RESOLVE_PAGE = 'seo.resolve_page'  # filter
    # SEO_ENTITY_ADAPTERS — filter, value=list[EntityAdapter], no kwargs.
    #   Registers the kinds of thing the store publishes. One adapter powers the
    #   head, sitemaps, feeds, the audit, the dashboard content table and
    #   IndexNow at once, so an app that adds a public page type registers here
    #   ONCE rather than in six places (the mechanism that replaces seo's
    #   hardcoded per-plugin sitemap generators; ADR 0008's intent, inverted).
    SEO_ENTITY_ADAPTERS = 'seo.entity_adapters'  # filter
    # SEO_JSONLD_GRAPH — filter, value=dict (a JSON-LD @graph document), kwargs:
    #   page=SeoPage, request. Every page emits ONE graph with stable @ids;
    #   owners enrich the node they are authoritative for — reviews adds
    #   aggregateRating/review, product_videos adds VideoObject, returns_portal
    #   adds MerchantReturnPolicy, shipping adds OfferShippingDetails,
    #   loyalty/subscriptions add MemberProgram, book_product adds Book. Nobody
    #   emits a second `<script type="application/ld+json">`.
    SEO_JSONLD_GRAPH = 'seo.jsonld_graph'  # filter
    # SEO_STRUCTURED_DATA_FOR_OBJECT — filter, value=dict|None, kwargs: obj=Any.
    #   The JSON-LD for a single object, for callers outside a request (the
    #   GraphQL `structuredData` fields on Product/Category). Exists so catalog's
    #   schema does not import seo's private helpers.
    SEO_STRUCTURED_DATA_FOR_OBJECT = 'seo.structured_data_for_object'  # filter
    # SEO_TEMPLATE_TOKENS — filter, value=dict[str, str], kwargs: obj=Any,
    #   kind=str. Tokens usable in merchant meta templates ("{name} by {author}
    #   — {site_name}"). Owners contribute the vocabulary for their own data
    #   (book_product: {author}, {isbn13}; metafields: {meta:ns.key}).
    SEO_TEMPLATE_TOKENS = 'seo.template_tokens'  # filter
    # SEO_ROBOTS_RULES — filter, value=RobotsDocument, no kwargs. Owners
    #   contribute their own Disallow lines (storefront: /cart/, /checkout/,
    #   /account/, /search/) instead of seo hardcoding another app's URL shapes.
    SEO_ROBOTS_RULES = 'seo.robots_rules'  # filter
    # SEO_SITEMAP_SOURCES — filter, value=list[SitemapSource], no kwargs. Each
    #   source yields entries (loc, lastmod, images, alternates) for the URLs its
    #   owner publishes. ADR 0008 says every public page belongs in the sitemap;
    #   this is how an app satisfies that without editing seo.
    SEO_SITEMAP_SOURCES = 'seo.sitemap_sources'  # filter
    # SEO_LLMS_SECTIONS — filter, value=list[dict] (each {title, lines:list[str]}),
    #   kwargs: base=str (site root, no trailing slash), full=bool. Extra
    #   `## Section` blocks for /llms.txt and /llms-full.txt. seo can only list
    #   `catalog.Product`, so a vertical whose catalogue lives in its own models
    #   published NOTHING to AI crawlers: the Montenegro marketplace served a
    #   "## Products" heading with no rows under it while 244 bookings and
    #   hotels were live and in the sitemap. Importing the vertical from seo
    #   would be the plugin→plugin coupling the ratchet blocks, so the owner
    #   answers instead.
    SEO_LLMS_SECTIONS = 'seo.llms_sections'  # filter
    # LANDING_PAGE_TRAFFIC — filter, value=dict, kwargs: paths (list of URL paths),
    #   since, until (dates on the store clock), channel ('organic'), source
    #   ('google'). What visits that started on each path brought in:
    #   {path: {'visits', 'purchases', 'sales': Money | None}}. Fired by seo's
    #   Search performance page beside Google's clicks for the same pages;
    #   analytics answers from its visit rows. Nothing answers without analytics,
    #   and the page shows Google's numbers only.
    LANDING_PAGE_TRAFFIC = 'analytics.landing_page_traffic'  # filter
    # EDGE_PURGE_URLS — fire, kwargs: urls=list[str] (absolute paths, e.g.
    #   ['/products/x/', '/sitemap.xml']), reason=str. "These URLs just changed
    #   at the origin; drop them from the CDN." Fired by seo when a SeoMeta
    #   override, a Redirect or a sitemap is written, and by media_3d when a
    #   product's 3D model changes: the changes that alter a
    #   cached HTML response without touching the product/category rows the
    #   existing PRODUCT_UPDATED/CATEGORY_UPDATED purges cover. cloudflare
    #   subscribes. Fail-soft and fire-and-forget: a CDN that refuses a purge
    #   must never fail the merchant's save.
    EDGE_PURGE_URLS = 'edge.purge_urls'  # fire

    # ── Customers (fire) ──────────────────────────────────────────────────
    # CUSTOMER_REGISTERED  — kwargs: customer=Customer.
    # CUSTOMER_LOGIN       — kwargs: customer=Customer.
    # NEWSLETTER_SUBSCRIBED — kwargs: email=str, source=str, customer=Customer|None.
    #                        Fired by newsletter.services.subscribe. The lead
    #                        capture that used to live in a storefront view the
    #                        newsletter plugin's own route shadowed (so it never
    #                        ran) now arrives here, where crm subscribes to it.
    CUSTOMER_REGISTERED = 'customer.registered'
    NEWSLETTER_SUBSCRIBED = 'newsletter.subscribed'
    CUSTOMER_LOGIN = 'customer.login'
    # CUSTOMER_EMAIL_VERIFIED — kwargs: customer=Customer, email=str.
    #                           The person just proved they control ``email``: an
    #                           emailed sign-in code (core.auth) or a confirmed
    #                           email link (allauth, bridged by customers). Signup
    #                           alone proves nothing (ACCOUNT_EMAIL_VERIFICATION is
    #                           'optional'), so anything that grants an account data
    #                           filed under an email — orders links guest orders —
    #                           waits for this, never for CUSTOMER_REGISTERED.
    CUSTOMER_EMAIL_VERIFIED = 'customer.email_verified'

    # ── Health (filter) ───────────────────────────────────────────────────
    # HEALTH_CHECKS — filter, value=list[dict]. The nightly health check
    #                 (core.errors.health) collects one
    #                 ``{'name': str, 'ok': bool, 'detail': str}`` per check;
    #                 each app appends its own (payments: can checkout take
    #                 money; orders: can a cart be priced; storefront: do the
    #                 public pages load). A failure is recorded as an ErrorEvent
    #                 and emailed to the operator the same night.
    HEALTH_CHECKS = 'health.checks'
    # RESTORE_LOSSES — filter, value=list[dict], kwargs: since=datetime (when the
    #                  backup was made). The restore screen asks each app what a
    #                  restore would replace; each appends ``{'label': str,
    #                  'count': int}`` for its own records since then (orders:
    #                  orders placed; customers: customers signed up; catalog:
    #                  products added or changed). Read by core.restore.losses.
    RESTORE_LOSSES = 'restore.losses'
    # CUSTOMER_SEGMENT_CHANGED — kwargs: customer=Customer, old=str, new=str.
    #                            Fired by customers.rfm on the nightly recompute
    #                            when a customer crosses into a different RFM segment;
    #                            the workflows plugin can trigger campaigns off it.
    CUSTOMER_SEGMENT_CHANGED = 'customer.segment_changed'
    # INVENTORY_OVERSTOCK_DETECTED — kwargs: variants=list[dict]. Fired by the daily
    #   stockout-forecast task for slow-moving / dead stock; workflows can trigger a
    #   markdown/promo campaign off it.
    INVENTORY_OVERSTOCK_DETECTED = 'inventory.overstock_detected'
    # LIVE_EVENT_STARTED / LIVE_EVENT_ENDED — kwargs: live_event=LiveEvent. Fired by
    #   the live_commerce dashboard "go live" / "end" actions; subscribers can
    #   push notifications, kick off a recording, or refresh a storefront cache.
    LIVE_EVENT_STARTED = 'live_commerce.event_started'
    LIVE_EVENT_ENDED = 'live_commerce.event_ended'

    # ── Auth (filter) ─────────────────────────────────────────────────────
    # AUTH_SECOND_FACTOR — filter, value=None|HttpResponse, kwargs:
    #   request=HttpRequest, user=Customer, next=str. Fired by core/auth
    #   otp_verify AFTER the email-OTP (first factor) succeeds but BEFORE
    #   login() establishes the session, and by core/auth/adapters.py's
    #   AccountAdapter.pre_login before any allauth sign-in (password, code,
    #   sign-up, reset, social). A subscriber that needs a second
    #   factor (the staff_mfa plugin) stashes the pending user + next in the
    #   session and returns an HttpResponse — a redirect to its challenge
    #   view — and the filter short-circuits login with that response. With
    #   no subscriber the value stays None and login proceeds unchanged, so
    #   disabling the plugin reverts to single-factor email-OTP exactly.
    AUTH_SECOND_FACTOR = 'auth.second_factor'  # filter

    # ── Bot check on public forms (filter) ────────────────────────────────
    # BOT_CHECK_WIDGET — filter, value='' (HTML), kwargs: form=str (the form's
    #   kind: 'contact', 'newsletter', 'sign_in', 'affiliates', 'withdrawal'), context=the
    #   template Context. The `{% bot_check %}` tag fires it inside a form; an
    #   app that protects that kind (cloudflare's Turnstile) returns its widget.
    # BOT_CHECK_PASSES — filter, value=True, kwargs: request=HttpRequest,
    #   form=str, token=str|None (the widget answer when it is no form field, e.g. a
    #   GraphQL argument). The form's view fires it before acting; the protecting app
    #   returns False for a missing or failed check. Nothing answers → the
    #   value stays True and every form works (core/bot_check.py).
    BOT_CHECK_WIDGET = 'bot_check.widget'  # filter
    BOT_CHECK_PASSES = 'bot_check.passes'  # filter

    # ── Inventory (fire) ──────────────────────────────────────────────────
    # PRODUCT_LOW_STOCK / PRODUCT_OUT_OF_STOCK — kwargs: stock_level=StockLevel.
    #   Fired by the inventory app once, after the write commits, when a change
    #   takes a stock row to its reorder point / to nothing left.
    PRODUCT_LOW_STOCK = 'product.low_stock'
    PRODUCT_OUT_OF_STOCK = 'product.out_of_stock'
    # INVENTORY_SET_STOCK — filter, value=False, kwargs: product=Product,
    #   quantity=int, warehouse_code=str (a code or name; '' = the default warehouse),
    #   reason=str, and variant=ProductVariant for a product with several. Fired by
    #   an importer for a row's stock and for variants made from options; the inventory
    #   app sets the units on hand (of a product sold in one form, when no variant is
    #   named) and returns True.
    #   Nothing answers (inventory off) → False, and the stock is not imported.
    INVENTORY_SET_STOCK = 'inventory.set_stock'  # filter

    # ── Returns (fire) ────────────────────────────────────────────────────
    # 'return.requested'  — kwargs: return_request=ReturnRequest.
    # 'return.approved'   — kwargs: return_request=ReturnRequest.
    # 'return.rejected'   — kwargs: return_request=ReturnRequest.
    # 'return.refunded'   — kwargs: return_request=ReturnRequest,
    #                       refund=Refund|None, store_credit=Money|None,
    #                       outcome='refund'|'store_credit'|'exchange',
    #                       exchange_order=Order|None, unmade=[{'order_item_id',
    #                       'variant_id', 'quantity'}] (the exchange lines that
    #                       could not be made, refunded instead; C4, v0.188.0).
    #                       Fired ONCE the return is fully closed (either
    #                       money refund OR store-credit issued). Distinct
    #                       from PAYMENT_REFUNDED — that fires per refund
    #                       (including direct admin refunds, no RMA);
    #                       'return.refunded' fires per RMA closure.
    #                       Inventory subscribes to restock the items.
    # 'refund.processed'  — RETIRED. RefundService.process now fires the
    #                       canonical PAYMENT_REFUNDED (kwargs: refund, order,
    #                       amount, actor). The old string had zero subscribers
    #                       while the real handlers waited on PAYMENT_REFUNDED,
    #                       so refund email/clawback/pixel never ran. Subscribe
    #                       to PAYMENT_REFUNDED.

    # ── Search (fire) ─────────────────────────────────────────────────────
    # SEARCH_PERFORMED — kwargs: query=str (the words typed; '' for a search
    #   by filters only), result_count=int, request=HttpRequest, and optionally
    #   filters=list[dict], one {'key', 'label', 'value', 'value_label'} per
    #   filter the search set (booking_marketplace: region, date, category,
    #   guests; the value is the raw key, slug or ISO date, the labels may be in
    #   the visitor's language). Fired on a search's first results page only.
    #   A reader that ranks words skips an empty query: analytics' top terms,
    #   GA4's `search` and the zero-result self-improvement collector.
    SEARCH_PERFORMED = 'search.performed'

    # ── Bookings and leads (fire) ─────────────────────────────────────────
    # Fired by booking_marketplace after the row commits, once per row, with
    # one shape, so no subscriber reads a booking model:
    #   enquiry= or booking= (the row), kind ('experience' | 'stay'),
    #   reference (the row's id as text), value (Money: the booking's total;
    #   None for an enquiry), items (list of {'id', 'name', 'category',
    #   'price': Money | None, 'quantity'}, in the store's default language),
    #   product (the catalog Product, or None: a hotel is none), customer
    #   (User | None), service_date (the date asked for, or None), request (the
    #   shopper's; None for a confirmation a host or staff member made later).
    # ENQUIRY_CREATED   — a guest asked about an experience or a stay.
    # BOOKING_CREATED   — a booking was made (confirmed or waiting for the host).
    # BOOKING_CONFIRMED — a booking is confirmed: right after BOOKING_CREATED
    #   when it is created confirmed (a stay always is), or when a pending one
    #   is confirmed later. Never twice for one booking. A booking has no order:
    #   none of the three adds to the store's sales.
    # QUOTE_REQUESTED — fire, after commit, once per request: a visitor asked for a quote
    #   on a product sold by quote. kwargs: kind='quote', reference (the request's id),
    #   value=None, items (list of {'id', 'name', 'category', 'price': None, 'quantity'}),
    #   product, customer (None), customer_email, request (the visitor's).
    QUOTE_REQUESTED = 'quote.requested'
    ENQUIRY_CREATED = 'enquiry.created'
    BOOKING_CREATED = 'booking.created'
    BOOKING_CONFIRMED = 'booking.confirmed'
    # ANALYTICS_FUNNELS — filter, value=list[dict], no kwargs. The funnels the
    #   analytics Funnel page offers as presets: {'key', 'label', 'steps':
    #   [{'label', 'events': [event names]}], 'default': bool (optional)}. A
    #   session reaches a step with any of its events. analytics answers with
    #   `shop`; an app adds its own (booking_marketplace: `bookings`) and says
    #   with `default` when it should open first. A disabled app's preset goes.
    ANALYTICS_FUNNELS = 'analytics.funnels'  # filter

    # ── AI (fire) ─────────────────────────────────────────────────────────
    AI_DESCRIPTION_GENERATED = 'ai.description_generated'
    AI_RECOMMENDATION_REQUESTED = 'ai.recommendation_requested'

    # ── Agent intents (fire) — emitted by plugins/installed/ai_assistant ──
    AGENT_INTENT_PROPOSED = 'agent.intent.proposed'
    AGENT_INTENT_AUTHORIZED = 'agent.intent.authorized'
    AGENT_INTENT_REJECTED = 'agent.intent.rejected'
    AGENT_INTENT_COMPLETED = 'agent.intent.completed'
    AGENT_INTENT_FAILED = 'agent.intent.failed'

    # ── Self-improvement engine (fire + subscribe) ────────────────────────
    # CSP_VIOLATION_REPORTED — kwargs: directive=str, blocked_uri=str,
    #                          document_uri=str, line=int|None, source_file=str.
    #                          Fired by api/views.csp_report on every report
    #                          the browser POSTs. Subscribed to by
    #                          core/self_improvement/collectors/csp.py.
    CSP_VIOLATION_REPORTED = 'csp.violation_reported'

    # ── CMS (fire) ────────────────────────────────────────────────────────
    CMS_FORM_SUBMITTED = 'cms.form_submitted'

    # ── Digital products (fire) ───────────────────────────────────────────
    # 'digital.tokens_issued' — kwargs: order=Order, tokens=list[DownloadToken].
    # DIGITAL_FILE_READY — fire, kwargs: variant (ProductVariant). A digital
    #   edition's file arrived after the edition was sold (audiobooks: a finished
    #   or uploaded narration). digital_products issues the download links that
    #   delivered orders were still waiting for, which a guest has no Library to find.
    DIGITAL_FILE_READY = 'digital.file_ready'
