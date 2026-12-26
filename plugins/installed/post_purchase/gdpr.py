"""post_purchase's slice of the GDPR export and erasure: survey answers.

``JourneyOptOut`` stays: it is what keeps a person who said no from being emailed.
"""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'NPSResponse', 'JourneyOptOut'}


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.post_purchase.models import (  # noqa: PLC0415
        JourneyOptOut,
        NPSResponse,
    )

    value['after_purchase.json'] = {
        'survey_answers': list(
            NPSResponse.objects.filter(customer=customer).values('score', 'comment', 'submitted_at')
        ),
        'follow_up_emails_refused': theirs(
            JourneyOptOut.objects.all(), customer, account='', email='email'
        ).exists(),
    }
    return value


def on_customer_anonymise(customer=None, **kwargs):
    from plugins.installed.post_purchase.models import NPSResponse  # noqa: PLC0415

    NPSResponse.objects.filter(customer=customer).update(comment='', customer=None)
