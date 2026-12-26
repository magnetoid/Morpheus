"""cms' slice of the GDPR export and erasure: what a person sent through a form."""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'FormSubmission'}


def _sent(customer):
    from plugins.installed.cms.models import FormSubmission  # noqa: PLC0415

    return theirs(FormSubmission.objects.all(), customer, account='', email='submitter_email')


def on_customer_export(value, customer=None, **kwargs):
    value['form_messages.json'] = list(
        _sent(customer).values('form__label', 'submitter_email', 'payload', 'created_at')
    )
    return value


def on_customer_anonymise(customer=None, **kwargs):
    _sent(customer).delete()
