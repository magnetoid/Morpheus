from decimal import Decimal

from django.db import migrations


def seed(apps, schema_editor):
    """Write the ledger of balances that predate it, changing none of them.

    Until v0.210.0 placing an order credited each share at once, and one of the two
    "mark paid" buttons never debited: whatever the shares and payouts do not explain
    becomes an 'opening' entry, which "Recheck balances" takes back out.
    """
    Account = apps.get_model('marketplace', 'VendorPayoutAccount')
    Entry = apps.get_model('marketplace', 'VendorLedgerEntry')
    Share = apps.get_model('marketplace', 'VendorOrder')
    Payout = apps.get_model('marketplace', 'VendorPayout')
    for acct in Account.objects.all():
        if Entry.objects.filter(account_id=acct.pk).exists():
            continue
        currency = str(acct.accrued_balance_currency)
        left = Decimal(getattr(acct.accrued_balance, 'amount', acct.accrued_balance))

        def add(kind, amount, note, acct=acct, currency=currency, **kw):
            Entry.objects.create(
                account_id=acct.pk,
                kind=kind,
                amount=amount,
                amount_currency=currency,
                note=note,
                **kw,
            )

        for share in Share.objects.filter(vendor_id=acct.vendor_id, net_currency=currency):
            net = Decimal(getattr(share.net, 'amount', share.net))
            add('order', net, 'Credited when the order was placed', vendor_order_id=share.pk)
            left -= net
        for payout in Payout.objects.filter(
            vendor_id=acct.vendor_id, status='paid', amount_currency=currency
        ):
            amount = Decimal(getattr(payout.amount, 'amount', payout.amount))
            add('payout', -amount, 'Payout')
            left += amount
        if left:
            add('opening', left, 'Earlier balance')


class Migration(migrations.Migration):
    dependencies = [('marketplace', '0004_vendorledgerentry')]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
