"""webhooks_ui's slice of the GDPR erasure: the address inside logged payloads."""

from __future__ import annotations

import json

COVERS = {'WebhookDelivery'}


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """The log keeps each delivery, and one still to be sent goes out, without the address."""
    from django.db.models import TextField  # noqa: PLC0415
    from django.db.models.functions import Cast  # noqa: PLC0415

    from plugins.installed.webhooks_ui.models import WebhookDelivery  # noqa: PLC0415

    if not customer.email:
        return
    # Whole JSON strings only: ann@x.test is not part of joann@x.test.
    written, blank = json.dumps(customer.email), json.dumps(sentinel_email)
    rows = WebhookDelivery.objects.annotate(text=Cast('payload', TextField()))
    for row in rows.filter(text__contains=written).iterator():
        row.payload = json.loads(json.dumps(row.payload).replace(written, blank))
        row.save(update_fields=['payload'])
