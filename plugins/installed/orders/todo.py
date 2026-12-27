"""Orders that wait for somebody: the rules the Orders list filters by and the home
page counts (DASHBOARD_TODAY), kept in one place so a count and its list agree.
"""

from __future__ import annotations

from datetime import timedelta

from django.db.models import DecimalField, Exists, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

#: A cancelled order whose money was kept is asked about for this long.
REFUND_DUE_DAYS = 30

_OPEN = ('pending', 'confirmed', 'processing', 'partially_fulfilled')
_MONEY_IN = ('paid', 'authorized', 'partially_refunded')


#: A refund that is not a return's: the return names its own, and the one made for an
#: exchange nobody paid carries only its number (``exchange.UNPAID_NOTE``).
_NOT_A_RETURN = Q(returns__isnull=True) & ~Q(notes__startswith='RMA ')


def _open_line():
    """A line with units still to send, ``fulfilment.open_lines`` as a query. A
    download left switched to "ships" is delivered by its own app, so it is no parcel
    (``editing``'s rule)."""
    from plugins.installed.orders.editing import _DELIVERED_PRODUCTS, _DELIVERED_VARIANTS
    from plugins.installed.orders.models import OrderItem

    return (
        OrderItem.objects.filter(order=OuterRef('pk'), fulfilled_quantity__lt=F('quantity'))
        .filter(
            Q(variant__isnull=False, variant__requires_shipping=True)
            | Q(variant__isnull=True, product__isnull=True)
            | Q(variant__isnull=True, product__requires_shipping=True)
        )
        .exclude(variant__isnull=False, variant__variant_type__in=_DELIVERED_VARIANTS)
        .exclude(product__isnull=False, product__product_type__in=_DELIVERED_PRODUCTS)
    )


def _paid_back(*only):
    """An order's processed refunds (narrowed by ``only``), 0 without one."""
    from plugins.installed.orders.models import Refund

    paid = Refund.objects.filter(*only, order=OuterRef('pk'), is_processed=True).order_by()
    money = DecimalField(max_digits=16, decimal_places=2)
    total = Subquery(paid.values('order').annotate(s=Sum('amount')).values('s'))
    return Coalesce(total, Value(0), output_field=money)


def to_ship(qs):
    """Open orders with goods to send whose money is in, held, or paid on delivery or on
    account. A bank transfer waits for its money first (``payment_to_confirm``), and an
    order staff marked fulfilled is done, whatever its parcels say. One on a company
    account keeps its mark whatever way to pay is tried later. What was left out of a
    parcel and paid back instead (Issue refund, ``cancellation``) is not sent any more; a
    return's refund is for goods that did leave, so it settles nothing here."""
    from plugins.installed.orders.offline import offline_gateways

    later = [slug for slug in offline_gateways() if slug != 'manual']
    unpaid = Q(payment_gateway__in=later) | Q(metadata__on_credit=True)
    money = DecimalField(max_digits=16, decimal_places=2)
    unsent = (
        _open_line()
        .order_by()
        .values('order')
        .annotate(v=Sum((F('quantity') - F('fulfilled_quantity')) * F('unit_price')))
        .values('v')
    )
    return (
        qs.filter(
            Q(payment_status__in=_MONEY_IN) | (Q(payment_status='unpaid') & unpaid),
            Exists(_open_line()),
            status__in=_OPEN,
        )
        .annotate(
            _paid_back=_paid_back(_NOT_A_RETURN),
            _unsent=Subquery(unsent, output_field=money),
        )
        .exclude(
            status='partially_fulfilled',
            payment_status='partially_refunded',
            _paid_back__gte=F('_unsent'),
        )
    )


def payment_to_confirm(qs):
    """Unpaid orders only staff will ever mark paid: a bank transfer from the day it is
    placed, cash on delivery once the parcel has left."""
    return qs.filter(payment_status='unpaid').filter(
        Q(payment_gateway='manual', status__in=(*_OPEN, 'fulfilled', 'shipped', 'delivered'))
        | Q(payment_gateway='cod', status__in=('fulfilled', 'shipped', 'delivered'))
    )


def refund_due(qs):
    """Orders cancelled lately that still hold the customer's money."""
    since = timezone.now() - timedelta(days=REFUND_DUE_DAYS)
    return (
        qs.filter(
            status='cancelled',
            payment_status__in=('paid', 'partially_refunded'),
            cancelled_at__gte=since,
            total__gt=0,
        )
        .annotate(_paid_back=_paid_back())
        .filter(_paid_back__lt=F('total'))
    )


#: The Orders list's ``?todo=`` filters: what each is called there, and its rule.
FILTERS = {
    'to_ship': ('orders to ship', to_ship),
    'refund_due': ('cancelled orders whose payment was not given back', refund_due),
}


def on_today(value, **kwargs):
    from core.today import item, plural
    from plugins.installed.orders.models import Order
    from plugins.installed.orders.refunds import ReturnRequest

    orders = Order.objects.all()
    n = to_ship(orders).count()
    value.append(
        item(
            'orders.to_ship',
            plural(n, 'order to ship', 'orders to ship'),
            n,
            '/dashboard/orders/?todo=to_ship',
            capability='orders.read',
            tone='warn',
            icon='truck',
            action='Ship orders',
        )
    )
    n = payment_to_confirm(orders).count()
    value.append(
        item(
            'orders.payment_to_confirm',
            plural(n, 'payment to confirm', 'payments to confirm'),
            n,
            '/dashboard/orders/?awaiting_payment=1',
            capability='orders.read',
            tone='warn',
            hint='Cash on delivery or a bank transfer nobody marked paid yet.',
            icon='wallet',
        )
    )
    n = refund_due(orders).count()
    value.append(
        item(
            'orders.refund_due',
            plural(n, 'cancelled order still paid', 'cancelled orders still paid'),
            n,
            '/dashboard/orders/?todo=refund_due',
            capability='orders.read',
            tone='danger',
            hint='The customer paid and has not been paid back.',
            icon='undo-2',
        )
    )
    for state, one, many in (
        ('requested', 'return to answer', 'returns to answer'),
        ('received', 'returned parcel to settle', 'returned parcels to settle'),
    ):
        n = ReturnRequest.objects.filter(state=state).count()
        value.append(
            item(
                f'returns.{state}',
                plural(n, one, many),
                n,
                f'/dashboard/returns/?state={state}',
                capability='orders.read',
                tone='warn',
                icon='package',
            )
        )
    return value
