"""cart_abandonment's slice of the GDPR export.

The list holds only people who said no to cart reminders. An erasure keeps it: deleting
the row is what would let the store email them again.
"""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'RecoverySuppression'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.cart_abandonment.models import RecoverySuppression  # noqa: PLC0415

    value['cart_reminders.json'] = {
        'reminders_refused': theirs(
            RecoverySuppression.objects.all(), customer, account='', email='email'
        ).exists()
    }
    return value
