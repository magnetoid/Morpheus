"""newsletter's slice of the GDPR export and erasure: the subscription and what was sent.

Only the confirmed address counts. The account link says who was signed in when an
address was typed, and anyone can type someone else's.
"""

from __future__ import annotations

from core.privacy import theirs

COVERS = {'NewsletterSubscriber', 'CampaignSend'}


def _subscriptions(customer):
    from plugins.installed.newsletter.models import NewsletterSubscriber  # noqa: PLC0415

    return theirs(NewsletterSubscriber.objects.all(), customer, account='', email='email')


def _sends(customer):
    from plugins.installed.newsletter.models import CampaignSend  # noqa: PLC0415

    return theirs(CampaignSend.objects.all(), customer, account='', email='email')


def on_customer_export(value, customer=None, **kwargs):
    value['newsletter.json'] = {
        'subscriptions': list(
            _subscriptions(customer).values('email', 'status', 'source', 'tags', 'created_at')
        ),
        'emails_sent': list(_sends(customer).values('campaign__name', 'email', 'ok', 'created_at')),
    }
    return value


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """The send stays as a count; the subscription goes, so nothing more is sent."""
    _sends(customer).update(email=sentinel_email)
    _subscriptions(customer).delete()
