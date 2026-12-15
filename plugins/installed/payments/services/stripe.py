import logging

import stripe
from django.conf import settings

from plugins.installed.payments.models import PaymentTransaction
from plugins.installed.payments.services.money import amount_to_minor
from plugins.registry import app_registry

logger = logging.getLogger('morpheus.payments.stripe')


def _event_time(created):
    """A Stripe event's ``created`` (seconds since the epoch) as an aware datetime, or None."""
    from datetime import UTC, datetime  # noqa: PLC0415

    try:
        return datetime.fromtimestamp(int(created), tz=UTC) if created else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


# ── Saved-card vault helpers ──────────────────────────────────────────────────
#
# Stripe stores cards against a Customer object. We mint one lazily the
# first time a logged-in shopper needs a vault (saved cards on
# checkout, the /account/payment-methods/ page, an off-session retry, …)
# and stash its id on Customer.stripe_customer_id so every future call
# is idempotent. We never delete this even if the customer detaches
# every card — re-using the same `cus_…` keeps Stripe-side analytics
# stable.


def _ensure_api_key():
    stripe.api_key = PaymentService.get_stripe_api_key()


def get_or_create_stripe_customer(customer) -> str:
    """Return the Stripe Customer id for this user, creating one if needed.

    Idempotent: a non-empty `customer.stripe_customer_id` is returned
    untouched. The metadata link back to the Morpheus customer pk lets
    Stripe-side support pivot between the two systems.
    """
    if not customer or not getattr(customer, 'is_authenticated', True):
        raise ValueError('Anonymous customers cannot save payment methods.')
    existing = (getattr(customer, 'stripe_customer_id', '') or '').strip()
    if existing:
        return existing
    _ensure_api_key()
    sc = stripe.Customer.create(
        email=getattr(customer, 'email', '') or '',
        name=getattr(customer, 'full_name', '') or getattr(customer, 'email', '') or '',
        metadata={'morpheus_customer_id': str(customer.pk)},
    )
    customer.stripe_customer_id = sc.id
    customer.save(update_fields=['stripe_customer_id'])
    return sc.id


def create_setup_intent(customer) -> str:
    """Mint a SetupIntent for collecting a card without an immediate charge.

    Returns the `client_secret` the front end mounts in a Stripe Element.
    """
    cus_id = get_or_create_stripe_customer(customer)
    _ensure_api_key()
    si = stripe.SetupIntent.create(
        customer=cus_id,
        payment_method_types=['card'],
        usage='off_session',
        metadata={'morpheus_customer_id': str(customer.pk)},
    )
    return si.client_secret


def list_payment_methods(customer) -> list:
    """Return the customer's saved cards from Stripe (empty list if none).

    Fail-soft: returns [] if the customer has no `stripe_customer_id`
    yet — there's nothing to list, no need to round-trip to Stripe."""
    sc_id = (getattr(customer, 'stripe_customer_id', '') or '').strip()
    if not sc_id:
        return []
    _ensure_api_key()
    resp = stripe.PaymentMethod.list(customer=sc_id, type='card')
    return list(getattr(resp, 'data', []) or [])


def detach_payment_method(payment_method_id: str, customer) -> bool:
    """Detach a card from this customer's vault after verifying ownership.

    The ownership check defeats a CSRF or guessed-id attack: even if an
    attacker submits a valid `pm_…` they don't own, Stripe-side it'd
    belong to a different Customer and we refuse to detach.
    """
    sc_id = (getattr(customer, 'stripe_customer_id', '') or '').strip()
    if not (sc_id and payment_method_id):
        return False
    _ensure_api_key()
    pm = stripe.PaymentMethod.retrieve(payment_method_id)
    if (getattr(pm, 'customer', '') or '') != sc_id:
        return False
    stripe.PaymentMethod.detach(payment_method_id)
    return True


def _maybe_attach_to_saved_cards(order, payment_intent_id: str) -> None:
    """After a PaymentIntent confirms, attach the card to the customer's
    Stripe vault IF the shopper opted in (`order.metadata.save_card`).

    Lives here (and not in the customers plugin) so the side effect
    rides on the existing webhook idempotency guarantees. Failures are
    logged and swallowed: a vault attach failure must not poison the
    success path of a paid order.
    """
    try:
        customer = getattr(order, 'customer', None)
        if customer is None or not payment_intent_id:
            return
        md = getattr(order, 'metadata', None) or {}
        flag = md.get('save_card') if isinstance(md, dict) else None
        if not flag:
            return
        cus_id = get_or_create_stripe_customer(customer)
        _ensure_api_key()
        pi = stripe.PaymentIntent.retrieve(payment_intent_id)
        pm_id = getattr(pi, 'payment_method', '') or ''
        if not pm_id:
            return
        pm = stripe.PaymentMethod.retrieve(pm_id)
        # Already attached to this customer? Nothing to do.
        if (getattr(pm, 'customer', '') or '') == cus_id:
            return
        stripe.PaymentMethod.attach(pm_id, customer=cus_id)
    except Exception:  # noqa: BLE001 — never break ORDER_PAID over a vault hiccup
        logger.warning(
            'save-card attach failed for order %s',
            getattr(order, 'pk', '?'),
            exc_info=True,
        )


class PaymentService:
    """
    Law 5: Business Logic Lives in Services
    Handles interactions with Stripe and internal transaction records.
    """

    @classmethod
    def get_stripe_api_key(cls):
        plugin = app_registry.get('payments')
        if plugin:
            return plugin.get_config_value('stripe_secret_key', settings.STRIPE_SECRET_KEY)
        return settings.STRIPE_SECRET_KEY

    @classmethod
    def get_stripe_public_key(cls) -> str:
        """The publishable key the Payment Element needs (Settings → Payments, else env)."""
        plugin = app_registry.get('payments')
        stored = plugin.get_config_value('stripe_public_key', '') if plugin else ''
        return stored or getattr(settings, 'STRIPE_PUBLIC_KEY', '') or ''

    @classmethod
    def create_payment_intent(cls, order):
        """
        Creates a Stripe PaymentIntent for a given Order.
        """
        stripe.api_key = cls.get_stripe_api_key()
        if not stripe.api_key:
            return {'success': False, 'error': 'Card payments are not set up for this store yet.'}

        from plugins.installed.payments.services.capture import capture_mode  # noqa: PLC0415

        # Amount in the currency's minor units (cents for USD; JPY has none).
        amount_minor = amount_to_minor(order.total.amount, order.total.currency.code)
        params = {
            'amount': amount_minor,
            'currency': order.total.currency.code.lower(),
            'metadata': {'order_id': str(order.id), 'order_number': order.order_number},
            # Let Stripe enable every payment method the merchant has turned on
            # in the dashboard (cards, Apple Pay, Google Pay, Link, Klarna, …).
            # Required for the Express Checkout + Payment Element combo to
            # render wallets.
            'automatic_payment_methods': {'enabled': True},
        }
        # idempotency_key prevents duplicate intents on retry — if Stripe has
        # already seen the same key + amount, it returns the original intent
        # instead of charging twice. Each parameter that can differ between
        # orders goes into the key, so one key never meets two shapes.
        idempotency_key = f'pi-{order.id}-{amount_minor}'
        if capture_mode(order) != 'immediate':
            # Authorize now, charge later (a parcel ships, or the merchant says).
            params['capture_method'] = 'manual'
            idempotency_key += '-manual'
        customer_id = cls._checkout_customer_id(order)
        if customer_id:
            # The shopper's saved cards, and the card they choose to save.
            params['customer'] = customer_id
            idempotency_key += f'-{customer_id}'
        # A released hold's intent is cancelled and can never be paid, so each
        # release starts a fresh intent (the payment link after a release).
        released = PaymentTransaction.objects.filter(
            order=order, provider='stripe', status=PaymentTransaction.Status.RELEASED
        ).count()
        if released:
            idempotency_key += f'-r{released}'

        try:
            intent = stripe.PaymentIntent.create(**params, idempotency_key=idempotency_key)

            # Record the pending transaction. A second attempt at the same order
            # (the payment step reloaded, the payment link) gets the same intent
            # back from the idempotency key, and keeps its one row (older
            # attempts may have left several: any one of them stands).
            tx = PaymentTransaction.objects.filter(
                order=order, provider='stripe', provider_transaction_id=intent.id
            ).first()
            if tx is None:
                tx = PaymentTransaction.objects.create(
                    order=order,
                    amount=order.total,
                    status=PaymentTransaction.Status.PENDING,
                    provider='stripe',
                    provider_transaction_id=intent.id,
                )

            return {'success': True, 'client_secret': intent.client_secret, 'transaction_id': tx.id}
        except stripe.error.StripeError as e:
            # Stripe's text can name the key or the account; the shopper sees
            # this message, so it stays generic and the detail goes to the log.
            logger.warning('stripe: payment intent for order %s failed: %s', order.order_number, e)
            return {
                'success': False,
                'error': 'Card payment could not be started. Please try again or choose '
                'another payment method.',
            }

    @staticmethod
    def _saved_card_settings() -> tuple[bool, bool]:
        """(show saved cards, offer to save the card) at the checkout's payment step."""
        plugin = app_registry.get('payments')
        if plugin is None:
            return False, False
        return (
            bool(plugin.get_config_value('checkout_show_saved_cards', False)),
            bool(plugin.get_config_value('checkout_offer_save_card', False)),
        )

    @classmethod
    def _checkout_customer_id(cls, order) -> str:
        """The Stripe customer a signed-in shopper's checkout payment belongs to,
        while saved cards are on (else ''). Kept on the order, so the payment
        page shows that customer's cards."""
        customer = getattr(order, 'customer', None)
        if customer is None or not any(cls._saved_card_settings()):
            return ''
        try:
            customer_id = get_or_create_stripe_customer(customer)
        except Exception:  # noqa: BLE001 — a vault hiccup must not stop the payment
            logger.warning('stripe: no customer for order %s', order.order_number, exc_info=True)
            return ''
        from plugins.installed.payments.services.capture import remember  # noqa: PLC0415

        remember(order, stripe_customer=customer_id)
        return customer_id

    @classmethod
    def checkout_customer_session(cls, order, user) -> str:
        """The client secret of a Stripe CustomerSession for the payment step,
        so the Payment Element shows the shopper's saved cards and offers to save
        the new one, by the two settings. '' for a guest, another user's order,
        or a payment started without a customer."""
        show, offer = cls._saved_card_settings()
        md = order.metadata if isinstance(getattr(order, 'metadata', None), dict) else {}
        customer_id = md.get('stripe_customer') or ''
        if not (show or offer) or not customer_id:
            return ''
        if not getattr(user, 'is_authenticated', False) or order.customer_id != user.pk:
            return ''
        features = {
            'payment_method_redisplay': 'enabled' if show else 'disabled',
            'payment_method_save': 'enabled' if offer else 'disabled',
            'payment_method_remove': 'disabled',
        }
        if show:
            # Cards the shopper saved here or on their account page; never one
            # kept only for a subscription's renewals.
            features['payment_method_allow_redisplay_filters'] = ['always', 'unspecified']
        if offer:
            features['payment_method_save_usage'] = 'off_session'
        stripe.api_key = cls.get_stripe_api_key()
        try:
            session = stripe.CustomerSession.create(
                customer=customer_id,
                components={'payment_element': {'enabled': True, 'features': features}},
            )
        except Exception:  # noqa: BLE001 — the card form works without saved cards
            logger.warning(
                'stripe: customer session for %s failed', order.order_number, exc_info=True
            )
            return ''
        return getattr(session, 'client_secret', '') or ''

    @classmethod
    def _intent_status(cls, intent_id: str) -> str:
        try:
            return str(stripe.PaymentIntent.retrieve(intent_id).status or '')
        except Exception:  # noqa: BLE001
            return ''

    @classmethod
    def capture_intent(cls, intent_id: str, *, idempotency_key: str) -> dict:
        """Take the money a held PaymentIntent authorized; the order becomes paid."""
        stripe.api_key = cls.get_stripe_api_key()
        if not stripe.api_key:
            return {'success': False, 'error': 'Card payments are not set up for this store.'}
        if not intent_id:
            return {'success': False, 'error': 'The payment has no Stripe reference.'}
        try:
            status = str(
                stripe.PaymentIntent.capture(intent_id, idempotency_key=idempotency_key).status
            )
        except stripe.error.StripeError as e:
            logger.warning('stripe: capture of %s failed: %s', intent_id, e)
            # Already taken (in Stripe's own dashboard, say), or given back.
            status = cls._intent_status(intent_id)
            if status == 'canceled':
                cls._mark_transaction_released(intent_id, 'Stripe says the hold was cancelled')
            if status != 'succeeded':
                reason = getattr(e, 'user_message', None) or str(e) or 'no reason given'
                return {'success': False, 'error': f'Stripe did not charge it: {reason}'}
        if status != 'succeeded':
            return {
                'success': False,
                'error': f'Stripe answered "{status}"; check the payment there.',
            }
        cls._mark_transaction_success(intent_id)
        return {'success': True}

    @classmethod
    def cancel_intent(cls, intent_id: str, reason: str = '') -> dict:
        """Give a PaymentIntent that has not been charged back to the card."""
        stripe.api_key = cls.get_stripe_api_key()
        if not (stripe.api_key and intent_id):
            return {'success': False, 'error': 'Card payments are not set up for this store.'}
        try:
            status = str(stripe.PaymentIntent.cancel(intent_id).status)
        except stripe.error.StripeError as e:
            logger.warning('stripe: cancel of %s failed: %s', intent_id, e)
            status = cls._intent_status(intent_id)
            if status == 'succeeded':
                return {'success': False, 'error': 'It was already charged; refund it instead.'}
            if status != 'canceled':
                reason_text = getattr(e, 'user_message', None) or str(e) or 'no reason given'
                return {'success': False, 'error': f'Stripe did not release it: {reason_text}'}
        cls._mark_transaction_released(intent_id, reason or 'The held payment was released')
        return {'success': True}

    @staticmethod
    def _is_this_stores_webhook(url: str) -> bool:
        """Whether a Stripe endpoint URL is this store's webhook receiver.

        Several stores can share one Stripe account, so the path alone would
        let another store's endpoint answer for this one: the host must be one
        this store answers on (``ALLOWED_HOSTS``, without the ``*`` wildcard,
        plus the ``SITE_BASE_URL`` host)."""
        from urllib.parse import urlsplit  # noqa: PLC0415

        from django.http.request import validate_host  # noqa: PLC0415

        from core.utils.site import site_base_url  # noqa: PLC0415

        parts = urlsplit(str(url or ''))
        if parts.path.rstrip('/') != '/payments/webhooks/stripe':
            return False
        allowed = [h for h in (getattr(settings, 'ALLOWED_HOSTS', None) or []) if h != '*']
        base_host = urlsplit(site_base_url()).hostname
        if base_host:
            allowed.append(base_host)
        host = (parts.hostname or '').lower()
        return bool(host) and validate_host(host, allowed)

    @classmethod
    def webhook_sends(cls, events: tuple[str, ...]) -> bool | None:
        """Whether a Stripe webhook endpoint pointing at this store sends every
        one of ``events`` (None when Stripe cannot be asked)."""
        stripe.api_key = cls.get_stripe_api_key()
        if not stripe.api_key:
            return None
        try:
            endpoints = stripe.WebhookEndpoint.list(limit=50)
        except Exception:  # noqa: BLE001
            return None
        for endpoint in getattr(endpoints, 'data', []) or []:
            if getattr(endpoint, 'status', 'enabled') != 'enabled':
                continue
            if not cls._is_this_stores_webhook(getattr(endpoint, 'url', '')):
                continue
            enabled = set(getattr(endpoint, 'enabled_events', []) or [])
            if '*' in enabled or set(events) <= enabled:
                return True
        return False

    @classmethod
    def redeem_delegated_token(cls, order, token):
        """Charge an ACP Shared Payment Token off-session for `order`.

        The agent already collected the card; we confirm in one shot
        (`confirm=True, off_session=True`) — no client secret, no 3DS
        challenge surface. The idempotency key is scoped to the ACP
        *session* (not the order/attempt) and the create params are
        attempt-stable, so a retried ``complete`` — including one after an
        ambiguous connection error — replays the original PaymentIntent
        instead of double-charging. Order linkage is attached afterwards via
        ``PaymentIntent.modify`` so it never destabilises the replayed
        params. Never raises: declines and Stripe errors come back as
        ``{'success': False, ...}`` (plus ``retryable: True`` for
        interrupted/processing outcomes) so the ACP view can map them to a
        conformant 422.
        """
        stripe.api_key = cls.get_stripe_api_key()

        amount_minor = amount_to_minor(order.total.amount, order.total.currency.code)
        # The ACP session id is attached by the ACP view (Order has no
        # metadata column — it rides as an instance attr; read fail-soft).
        md = getattr(order, 'metadata', None) or {}
        acp = md.get('acp') if isinstance(md, dict) else None
        acp_session = str((acp or {}).get('session_id') or '')
        if acp_session:
            idempotency_key = f'acp-{acp_session}'
        else:
            logger.warning(
                'redeem_delegated_token: order %s has no ACP session id; '
                'falling back to an order-scoped idempotency key',
                order.pk,
            )
            idempotency_key = f'acp-{order.id}'

        try:
            intent = stripe.PaymentIntent.create(
                amount=amount_minor,
                currency=order.total.currency.code.lower(),
                payment_method=token,
                confirm=True,
                off_session=True,
                metadata={'acp_session': acp_session},
                idempotency_key=idempotency_key,
            )
        except stripe.error.CardError as e:
            message = e.user_message or 'Payment was declined.'
            PaymentTransaction.objects.create(
                order=order,
                amount=order.total,
                status=PaymentTransaction.Status.FAILED,
                provider='stripe',
                error_message=message,
            )
            return {'success': False, 'error': message, 'decline_code': e.code or ''}
        except stripe.error.APIConnectionError as e:
            # Ambiguous outcome — the charge may or may not have reached
            # Stripe (timeouts land here too; stripe-python wraps them in
            # APIConnectionError). No intent id is known so no transaction
            # row; the caller retries the SAME session and the session-scoped
            # idempotency key makes the replay safe.
            logger.warning('redeem_delegated_token: connection error for order %s: %s', order.pk, e)
            return {
                'success': False,
                'error': 'Payment processing was interrupted — retry this completion.',
                'retryable': True,
            }
        except stripe.error.StripeError as e:
            # Log the raw error server-side; never leak Stripe internals to
            # the agent-facing surface.
            logger.error(
                'redeem_delegated_token: stripe error for order %s: %s',
                order.pk,
                e,
                exc_info=True,
            )
            return {'success': False, 'error': 'Payment could not be processed.'}

        # Order linkage lives OUTSIDE the idempotent create so a replayed
        # retry sends byte-identical create params. Best-effort: a linkage
        # hiccup must never fail an already-confirmed charge.
        try:
            stripe.PaymentIntent.modify(
                intent.id,
                metadata={
                    'acp_session': acp_session,
                    'order_id': str(order.id),
                    'order_number': order.order_number,
                },
            )
        except Exception:  # noqa: BLE001 — linkage is best-effort
            logger.warning(
                'redeem_delegated_token: metadata linkage failed for intent %s', intent.id
            )

        if intent.status == 'processing':
            # Asynchronous confirmation — not failed, not yet paid. The
            # payment_intent.succeeded webhook promotes this PENDING row
            # when the charge settles.
            PaymentTransaction.objects.create(
                order=order,
                amount=order.total,
                status=PaymentTransaction.Status.PENDING,
                provider='stripe',
                provider_transaction_id=intent.id,
            )
            return {
                'success': False,
                'error': 'Payment is processing.',
                'decline_code': 'processing',
                'retryable': True,
            }

        if intent.status != 'succeeded':
            # requires_action & friends — agents can't drive a 3DS
            # challenge in v1, so treat it as a decline.
            message = 'Payment requires additional authentication'
            PaymentTransaction.objects.create(
                order=order,
                amount=order.total,
                status=PaymentTransaction.Status.FAILED,
                provider='stripe',
                provider_transaction_id=intent.id,
                error_message=message,
            )
            return {'success': False, 'error': message, 'decline_code': 'authentication_required'}

        tx = PaymentTransaction.objects.create(
            order=order,
            amount=order.total,
            status=PaymentTransaction.Status.SUCCEEDED,
            provider='stripe',
            provider_transaction_id=intent.id,
        )
        return {'success': True, 'transaction_id': tx.id, 'payment_intent_id': intent.id}

    @classmethod
    def verify_webhook(cls, payload, sig_header):
        """Construct + signature-verify a Stripe webhook event.

        Single source of the construct-event logic, shared by
        ``process_webhook`` and ``StripeGateway.webhook_verify``. Returns the
        ``stripe.Event`` on success; raises ``ValueError`` on a malformed
        payload / ``stripe.error.SignatureVerificationError`` on a bad
        signature — ``process_webhook`` maps those to its "Invalid
        payload/signature" responses, while the gateway wraps them into
        ``None``.
        """
        plugin = app_registry.get('payments')
        webhook_secret = (
            plugin.get_config_value('stripe_webhook_secret', settings.STRIPE_WEBHOOK_SECRET)
            if plugin
            else settings.STRIPE_WEBHOOK_SECRET
        )
        stripe.api_key = cls.get_stripe_api_key()
        return stripe.Webhook.construct_event(payload, sig_header, webhook_secret)

    @classmethod
    def process_webhook(cls, payload, sig_header):
        """
        Processes a Stripe webhook to update transaction statuses.

        Idempotent. Every Stripe event carries a unique ``event.id`` and
        Stripe retries the endpoint aggressively until it sees 2xx, so
        the same event arrives multiple times in normal operation. The
        first thing we do is insert a ``StripeWebhookEvent`` row; the
        unique constraint on ``stripe_event_id`` turns concurrent /
        retried deliveries into an ``IntegrityError`` we treat as
        "already processed, return success".
        """
        from django.db import IntegrityError  # noqa: PLC0415
        from django.db import transaction as db_tx  # noqa: PLC0415
        from django.utils import timezone  # noqa: PLC0415

        from plugins.installed.payments.models import StripeWebhookEvent  # noqa: PLC0415

        try:
            event = cls.verify_webhook(payload, sig_header)
        except ValueError as e:
            raise Exception('Invalid payload') from e
        except stripe.error.SignatureVerificationError as e:
            raise Exception('Invalid signature') from e

        try:
            # The savepoint matters: without it, the failed INSERT poisons
            # any enclosing transaction (tests, ATOMIC_REQUESTS) and every
            # later query raises TransactionManagementError.
            with db_tx.atomic():
                event_row = StripeWebhookEvent.objects.create(
                    stripe_event_id=event.id,
                    event_type=event.type,
                    payload=event.to_dict() if hasattr(event, 'to_dict') else dict(event),
                )
        except IntegrityError:
            # Duplicate event id — Stripe retried while the first
            # delivery was still in flight (or completed). The original
            # handler owns the side effects. EXCEPT when that handler failed:
            # it recorded the error and re-raised precisely so Stripe would
            # retry, and 200-OK'ing the retry unprocessed lost the payment for
            # good. Claim the failed row (clearing the error is the atomic
            # claim, so two concurrent retries can't both run it) and re-run.
            claimed = (
                StripeWebhookEvent.objects.filter(stripe_event_id=event.id, is_processed=False)
                .exclude(error='')
                .update(error='')
            )
            if not claimed:
                return True
            event_row = StripeWebhookEvent.objects.get(stripe_event_id=event.id)

        try:
            if event.type == 'payment_intent.succeeded':
                payment_intent = event.data.object
                cls._mark_transaction_success(payment_intent.id)
            elif event.type == 'payment_intent.amount_capturable_updated':
                # A manual-capture intent was confirmed: the money is held. The
                # hold's clock starts when Stripe authorized it, not when a
                # delayed or retried delivery arrives.
                cls._mark_transaction_authorized(
                    event.data.object.id, at=_event_time(getattr(event, 'created', None))
                )
            elif event.type == 'payment_intent.canceled':
                cls._mark_transaction_released(
                    event.data.object.id, 'Stripe cancelled the payment, so nothing was charged'
                )
            elif event.type == 'payment_intent.payment_failed':
                payment_intent = event.data.object
                cls._mark_transaction_failed(
                    payment_intent.id, payment_intent.last_payment_error.message
                )
            else:
                # Payments owns only payment_intent.*; every OTHER Stripe event
                # type (invoice.*, customer.subscription.*, …) is fanned out to
                # the STRIPE_WEBHOOK_EVENT hook so an optional consumer plugin
                # reconciles it without payments importing that plugin. The
                # dispatch is itself fail-soft, so it never lands in the
                # record-and-reraise branch below.
                cls._dispatch_stripe_event_hook(event.type, event_row.payload)
        except Exception as exc:  # noqa: BLE001 — record + re-raise so Stripe retries
            # Never blank: a recorded error is what lets the retry claim the row.
            event_row.error = (str(exc) or type(exc).__name__)[:5000]
            event_row.save(update_fields=['error'])
            raise
        event_row.is_processed = True
        event_row.processed_at = timezone.now()
        event_row.save(update_fields=['is_processed', 'processed_at'])
        return True

    @classmethod
    def _mark_transaction_success(cls, intent_id):
        """Idempotent — the `select_for_update` + status check guarantees
        ORDER_PAID fires exactly once per payment, even if Stripe retries
        the webhook concurrently (it does, aggressively)."""
        from django.db import transaction as db_tx  # noqa: PLC0415

        from morpheus.core import MorpheusEvents, hook_registry  # noqa: PLC0415

        with db_tx.atomic():
            tx = (
                PaymentTransaction.objects.select_for_update()
                .filter(provider_transaction_id=intent_id)
                .first()
            )
            if not tx or tx.status == PaymentTransaction.Status.SUCCEEDED:
                return  # already processed — webhook retry, ignore

            tx.status = PaymentTransaction.Status.SUCCEEDED
            tx.save(update_fields=['status'])

            # Advance both Order columns. Status was previously left at
            # 'pending' so the dashboard kept showing paid orders as
            # unpaid; flip to 'confirmed' so the order list, fulfillment
            # queue, and analytics all see the correct state.
            # Order.status is a protected FSMField — direct assignment
            # raises AttributeError — so go through the confirm()
            # transition, which also logs the ORDER_CONFIRMED event.
            order = tx.order
            order.payment_status = 'paid'
            if order.status == 'pending':
                order.confirm()
                order.save(update_fields=['payment_status', 'status'])
            else:
                order.save(update_fields=['payment_status'])

        # Saved-card vault: if the shopper opted in at checkout (stored
        # on order.metadata.save_card), attach the card they just used
        # to their Stripe Customer so it's available for off-session
        # reuse. Runs OUTSIDE the DB transaction — a Stripe RTT inside a
        # locked row would hold the lock far longer than necessary.
        _maybe_attach_to_saved_cards(order, intent_id)

        # Fire AFTER the transaction commits so subscribers see the new
        # row state and don't have to worry about partial writes.
        # PAYMENT_CAPTURED had subscribers (webhooks_ui's merchant fan-out,
        # analytics) but no producer, so a merchant who configured a
        # `payment.captured` webhook never received one.
        hook_registry.fire(MorpheusEvents.PAYMENT_CAPTURED, payment=tx, order=order)
        hook_registry.fire(MorpheusEvents.ORDER_PAID, order=order)

    @classmethod
    def _mark_transaction_failed(cls, intent_id, error_msg):
        """Atomic + select_for_update to mirror _mark_transaction_success.

        Without the lock, a concurrent webhook retry + a manual admin
        update can torn-write `status` and `error_message` on the same
        row. Also short-circuits when the transaction is already in a
        terminal state so a re-delivery doesn't overwrite a later
        success-then-refund history. Fires ``PAYMENT_FAILED`` once the
        row has changed (orders records it on the timeline).
        """
        from django.db import transaction as db_tx  # noqa: PLC0415

        with db_tx.atomic():
            tx = (
                PaymentTransaction.objects.select_for_update()
                .filter(provider_transaction_id=intent_id)
                .first()
            )
            # Only a payment still waiting can fail: a held, taken, released or
            # refunded one keeps its state when a late failure arrives. A second
            # decline of the same payment records its reason and fires nothing.
            Status = PaymentTransaction.Status
            if not tx or tx.status not in (Status.PENDING, Status.FAILED):
                return
            first = tx.status == Status.PENDING
            tx.status = Status.FAILED
            tx.error_message = error_msg
            tx.save(update_fields=['status', 'error_message'])
            order = tx.order
        if not first:
            return

        from morpheus.core import MorpheusEvents, hook_registry  # noqa: PLC0415

        hook_registry.fire(
            MorpheusEvents.PAYMENT_FAILED, payment=tx, order=order, error=error_msg or ''
        )

    @classmethod
    def _mark_transaction_authorized(cls, intent_id, at=None):
        """The card was authorized and the money held (a manual-capture intent).

        The order is confirmed, as a paid one is, so it is not expired as an
        abandoned checkout; it becomes paid when the hold is captured. A hold
        that must never be charged (the order is closed, already paid, or holds
        another payment: ``capture.surplus_reason``) is recorded and given back,
        and leaves the order as it was.
        """
        from django.db import transaction as db_tx  # noqa: PLC0415
        from django.utils import timezone  # noqa: PLC0415

        from plugins.installed.payments.services.capture import (  # noqa: PLC0415
            capture_if_shipped,
            schedule_release,
            surplus_reason,
        )

        with db_tx.atomic():
            tx = (
                PaymentTransaction.objects.select_for_update()
                .filter(provider_transaction_id=intent_id)
                .first()
            )
            # A declined first card leaves the row FAILED; the next card the
            # shopper tries on the same intent can still be authorized.
            if not tx or tx.status not in (
                PaymentTransaction.Status.PENDING,
                PaymentTransaction.Status.FAILED,
            ):
                return
            tx.status = PaymentTransaction.Status.AUTHORIZED
            tx.authorized_at = at or timezone.now()
            tx.error_message = ''
            tx.save(update_fields=['status', 'authorized_at', 'error_message'])
            order = type(tx.order).objects.select_for_update().get(pk=tx.order_id)
            surplus = surplus_reason(order, tx)
            if surplus:
                order.log_event('PAYMENT_AUTHORIZED', message=f'{tx.amount} held on the card')
                schedule_release(order, surplus, tx=tx)
                return
            order.payment_status = 'authorized'
            if order.status == 'pending':
                order.confirm()
                order.save(update_fields=['payment_status', 'status'])
            else:
                order.save(update_fields=['payment_status'])
            order.log_event('PAYMENT_AUTHORIZED', message=f'{tx.amount} held on the card')
            capture_if_shipped(order)

    @classmethod
    def _mark_transaction_released(cls, intent_id, reason: str = ''):
        """A payment that was never charged was given back (or Stripe cancelled it)."""
        from django.db import transaction as db_tx  # noqa: PLC0415

        with db_tx.atomic():
            tx = (
                PaymentTransaction.objects.select_for_update()
                .filter(provider_transaction_id=intent_id)
                .first()
            )
            if not tx or tx.status not in (
                PaymentTransaction.Status.PENDING,
                PaymentTransaction.Status.AUTHORIZED,
            ):
                return
            held = tx.status == PaymentTransaction.Status.AUTHORIZED
            tx.status = PaymentTransaction.Status.RELEASED
            tx.save(update_fields=['status'])
            if held:
                order = tx.order
                still_held = (
                    PaymentTransaction.objects.filter(
                        order=order, status=PaymentTransaction.Status.AUTHORIZED
                    )
                    .exclude(pk=tx.pk)
                    .exists()
                )
                if order.payment_status == 'authorized' and not still_held:
                    order.payment_status = 'released'
                    order.save(update_fields=['payment_status'])
                order.log_event('PAYMENT_RELEASED', message=(reason or '')[:240])

    @classmethod
    def _dispatch_stripe_event_hook(cls, event_type, payload):
        """Offer a non-payment-intent Stripe event to the core hook bus.

        Payments owns only ``payment_intent.*``; every OTHER event type is
        fanned out through ``STRIPE_WEBHOOK_EVENT`` so an optional consumer —
        the subscriptions billing reconciler — can react WITHOUT payments
        importing it (the core-boundary + no-cross-plugin-import contract).
        Fail-soft: a broken subscriber must never fail the webhook, or Stripe
        would retry an already-recorded event forever. The ``StripeWebhookEvent``
        unique-id guard upstream means a redelivery never reaches here twice.
        """
        try:
            from morpheus.core import MorpheusEvents, hook_registry  # noqa: PLC0415

            # NB: the payload kwarg is ``payload=`` (not ``event=``) — the bus's
            # fire(event, **kwargs) reserves ``event`` for the event *name*, so a
            # kwarg of that name collides. Subscribers read ``payload``.
            hook_registry.fire(
                MorpheusEvents.STRIPE_WEBHOOK_EVENT,
                event_type=event_type,
                payload=payload,
            )
        except Exception:  # noqa: BLE001 — a subscriber must not break the webhook
            logger.warning('stripe webhook: hook dispatch failed for %s', event_type, exc_info=True)
