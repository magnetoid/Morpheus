"""affiliates' slice of the GDPR export hook — Affiliate rows + commissions."""

from __future__ import annotations

COVERS = {'Affiliate'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.affiliates.models import (  # noqa: PLC0415
        Affiliate,
        AffiliateConversion,
    )

    affiliates = []
    for aff in Affiliate.objects.filter(user=customer):
        conversions = [
            {
                'order': c.order.order_number if c.order_id else '',
                'commission': str(c.commission),
                'status': c.status,
                'created_at': c.created_at,
            }
            for c in AffiliateConversion.objects.filter(affiliate=aff).select_related('order')
        ]
        affiliates.append(
            {
                'handle': aff.handle,
                'status': aff.status,
                'display_name': aff.display_name,
                'company': aff.company,
                'payout_email': aff.payout_email,
                'accrued_balance': str(aff.accrued_balance),
                'lifetime_paid': str(aff.lifetime_paid),
                'created_at': aff.created_at,
                'approved_at': aff.approved_at,
                'conversions': conversions,
            }
        )
    value['affiliate.json'] = affiliates
    return value


def on_customer_anonymise(customer=None, **kwargs):
    """Commissions are accounts and stay. A payout address stays while money is owed,
    or may be once a waiting commission is approved: without it there is nobody to pay."""
    from plugins.installed.affiliates.models import Affiliate  # noqa: PLC0415

    mine = Affiliate.objects.filter(user=customer)
    mine.update(display_name='Deleted user', company='', notes='')
    for aff in mine:
        waiting = aff.conversions.filter(status__in=('pending', 'approved')).exists()
        owed = waiting or aff.accrued_balance.amount > 0
        # One paid through the account's own address keeps it here until then.
        aff.payout_email = (aff.payout_email or customer.email) if owed else ''
        aff.save(update_fields=['payout_email'])
