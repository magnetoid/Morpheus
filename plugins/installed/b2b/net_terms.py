"""Paying later: a company's agreed days and credit limit, as a way to pay.

``NetTermsGateway`` is offered at checkout and on a payment link to a signed-in customer
whose company has an active agreement with room left, once they have confirmed their
email address: staff name a company's buyers by email, and anyone can sign up under one.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from plugins.installed.payments.gateway import PaymentGateway

SLUG = 'net_terms'
#: On the order: {'account': id, 'company': name, 'days': 30, 'due': '2027-01-14'}.
KEY = 'net_terms'


class TermsError(ValueError):
    """Why this order cannot go on the company's account, for the customer."""


def enabled() -> bool:
    from plugins.registry import app_registry

    return app_registry.is_active('b2b') and bool(
        app_registry.get('b2b').get_config_value('net_terms_enabled', False)
    )


def unpaid_orders(account, *, but=None):
    """The company's orders still to be paid, oldest first."""
    from plugins.installed.orders.models import Order

    rows = (
        Order.objects.filter(metadata__net_terms__account=str(account.pk))
        .filter(payment_status__in=('', 'unpaid', 'released'))
        .exclude(status__in=('cancelled', 'refunded'))
        .order_by('placed_at')
    )
    return rows.exclude(pk=but) if but else rows


def owed(account, currency: str, *, but=None) -> Decimal:
    return sum(
        (
            o.total.amount
            for o in unpaid_orders(account, but=but)
            if str(o.total.currency) == currency
        ),
        Decimal('0'),
    )


def room(agreement, *, but=None) -> Decimal | None:
    """What the company may still put on its account; None is no limit."""
    limit = agreement.credit_limit
    if limit is None:
        return None
    return limit.amount - owed(agreement.account, str(limit.currency), but=but)


def due_date(order) -> date | None:
    terms = (order.metadata or {}).get(KEY) if isinstance(order.metadata, dict) else None
    try:
        return date.fromisoformat(terms['due'])
    except (KeyError, TypeError, ValueError):
        return None


def _agreements(user):
    from core.auth import verified
    from plugins.installed.b2b.models import NetTermsAgreement

    if not enabled() or not getattr(user, 'is_authenticated', False):
        return NetTermsAgreement.objects.none()
    if not verified.is_verified(user):
        return NetTermsAgreement.objects.none()
    return (
        NetTermsAgreement.objects.filter(is_active=True, account__customers=user.pk)
        .select_related('account')
        .order_by('account__name')
    )


def terms_for(user):
    """The agreement ``user`` can pay on now, or None."""
    for agreement in _agreements(user):
        left = room(agreement)
        if left is None or left > 0:
            return agreement
    return None


@transaction.atomic
def put_on_account(order):
    """Write the company's terms on ``order``: who owes it and by when.

    The agreement's row is locked while the limit is checked, so two checkouts at once
    cannot both take its last room. Asking again keeps the first due date. Raises
    TermsError, changing nothing.
    """
    from plugins.installed.b2b.models import NetTermsAgreement
    from plugins.installed.orders.models import Order
    from plugins.installed.orders.payment_deadline import KEY as PAY_BY
    from plugins.installed.payments import pay_link

    row = Order.objects.select_for_update().get(pk=order.pk)
    if pay_link.state(row) != 'payable':
        raise TermsError('This order cannot be paid any more.')
    if due_date(row) is not None:
        Order.objects.filter(pk=row.pk).update(payment_gateway=SLUG)
        order.payment_gateway, order.metadata = SLUG, row.metadata
        return
    ids = [a.pk for a in _agreements(row.customer)]
    chosen = None
    for agreement in NetTermsAgreement.objects.select_for_update().filter(
        pk__in=ids, is_active=True
    ):
        left = room(agreement, but=row.pk)
        same = left is None or str(agreement.credit_limit.currency) == str(row.total.currency)
        if same and (left is None or row.total.amount <= left):
            chosen = agreement
            break
    if chosen is None:
        if not ids:
            raise TermsError('Payment terms are not available for this order.')
        raise TermsError(
            "This order goes over your company's credit limit. Please choose another way to pay."
        )
    due = timezone.localdate() + timedelta(days=chosen.net_days)
    metadata = {
        **(row.metadata if isinstance(row.metadata, dict) else {}),
        KEY: {
            'account': str(chosen.account_id),
            'company': chosen.account.name,
            'days': chosen.net_days,
            'due': due.isoformat(),
        },
        pay_link.ON_CREDIT: True,  # still payable from its link once it has shipped
        PAY_BY: None,  # whatever way to pay is tried later, the sweep leaves it
    }
    Order.objects.filter(pk=row.pk).update(payment_gateway=SLUG, metadata=metadata)
    order.payment_gateway, order.metadata = SLUG, metadata
    order.log_event(
        'ON_ACCOUNT',
        message=f'{chosen.account.name} pays within {chosen.net_days} days, by {due:%Y-%m-%d}.',
    )
    transaction.on_commit(lambda: _email(order, due))


def _email(order, due) -> None:
    from core.emails.handlers import send_templated_email
    from plugins.installed.payments import pay_link

    send_templated_email(
        'b2b_on_account',
        to=pay_link.recipient(order),
        subject=f'Order #{order.order_number} is on your company account',
        ctx={'order': order, 'due': due, 'pay_url': pay_link.pay_url(order)},
    )


@transaction.atomic
def set_terms(account, *, days: int, limit=None, active: bool = True):
    """Agree ``days`` and a credit limit (None: no limit) with a company."""
    from djmoney.money import Money

    from core.pricing import store_currency
    from plugins.installed.b2b.models import NetTermsAgreement

    if days not in dict(NetTermsAgreement.NET_DAYS_CHOICES):
        raise TermsError('Choose 15, 30, 45, 60 or 90 days.')
    agreement, _ = NetTermsAgreement.objects.update_or_create(
        account=account,
        defaults={
            'net_days': days,
            'credit_limit': None if limit is None else Money(limit, store_currency()),
            'is_active': bool(active),
        },
    )
    return agreement


class NetTermsGateway(PaymentGateway):
    slug = SLUG
    label = 'Payment terms'
    supports_refunds = False
    supports_webhooks = False
    on_credit = True

    def is_configured(self) -> bool:
        return enabled()

    def offered_to(self, user) -> bool:
        return terms_for(user) is not None

    def label_for(self, user) -> str:
        agreement = terms_for(user)
        return f'Pay within {agreement.net_days} days' if agreement else self.label

    def create_payment_intent(self, *, order, **kwargs) -> dict:
        try:
            put_on_account(order)
        except TermsError as e:
            return {'success': False, 'error': str(e)}
        return {'success': True, 'transaction_id': str(order.id)}
