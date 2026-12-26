"""crm's slice of the GDPR export and erasure: leads, notes, chats, emails, activity."""

from __future__ import annotations

from core.privacy import names_address, owned_email, theirs

COVERS = {
    'Lead',
    'CustomerNote',
    'ChatThread',
    'ChatMessage',
    'MailMessage',
    'Interaction',
    'CrmTask',
    'Deal',
}


def _leads(customer):
    from plugins.installed.crm.models import Lead  # noqa: PLC0415

    return theirs(
        Lead.objects.all(), customer, account='converted_customer', email='email', link_proves=False
    )


def _chats(customer):
    from plugins.installed.crm.models import ChatThread  # noqa: PLC0415

    return theirs(ChatThread.objects.all(), customer, email='email')


def _mail(customer) -> list:
    """The store's copies of emails to and from them."""
    from django.db.models import Q  # noqa: PLC0415

    from plugins.installed.crm.models import MailAccount, MailMessage  # noqa: PLC0415

    # The sync links an email to an account by its address alone. And every email in a
    # mailbox names the mailbox: whoever signs in with it owns none of them.
    address = owned_email(customer)
    if not address or MailAccount.objects.filter(email_address__iexact=address).exists():
        return []
    wanted = Q(customer=customer) | Q(customer__isnull=True) & (
        Q(from_address__icontains=address) | Q(to_addresses__icontains=address)
    )
    return [
        m
        for m in MailMessage.objects.filter(wanted)
        if m.customer_id
        or names_address(m.from_address, address)
        or names_address(m.to_addresses, address)
    ]


def _about(model, customer):
    """Generic rows (activity, tasks) about the account or one of its leads."""
    from django.contrib.auth import get_user_model  # noqa: PLC0415
    from django.contrib.contenttypes.models import ContentType  # noqa: PLC0415
    from django.db.models import Q  # noqa: PLC0415

    from plugins.installed.crm.models import Lead  # noqa: PLC0415

    types = ContentType.objects
    leads = [str(pk) for pk in _leads(customer).values_list('pk', flat=True)]
    return model.objects.filter(
        Q(subject_type=types.get_for_model(get_user_model()), subject_id=str(customer.pk))
        | Q(subject_type=types.get_for_model(Lead), subject_id__in=leads)
    )


def on_customer_export(value, customer=None, **kwargs):
    from plugins.installed.crm.models import CustomerNote, Interaction  # noqa: PLC0415

    value['contact_history.json'] = {
        'leads': list(
            _leads(customer).values(
                'email',
                'first_name',
                'last_name',
                'phone',
                'company',
                'source',
                'status',
                'created_at',
            )
        ),
        'notes_about_you': list(
            CustomerNote.objects.filter(customer=customer).values('body', 'created_at')
        ),
        'activity': list(
            _about(Interaction, customer).values(
                'kind', 'direction', 'summary', 'body', 'created_at'
            )
        ),
        'chats': [
            {
                'started_at': thread.created_at,
                'email': thread.email,
                'messages': list(thread.messages.values('sender', 'body', 'created_at')),
            }
            for thread in _chats(customer).prefetch_related('messages')
        ],
        'emails': [
            {
                'direction': m.direction,
                'from': m.from_address,
                'to': m.to_addresses,
                'subject': m.subject,
                'body': m.body_text,
                'date': m.created_at,
            }
            for m in _mail(customer)
        ],
    }
    return value


def on_customer_anonymise(customer=None, sentinel_email='', **kwargs):
    """Delete what is only about them. An email's row stays, emptied: the mailbox still
    has the message, and a missing row would be read in again at the next sync."""
    from plugins.installed.crm.models import (  # noqa: PLC0415
        CrmTask,
        CustomerNote,
        Deal,
        Interaction,
        MailMessage,
    )

    MailMessage.objects.filter(pk__in=[m.pk for m in _mail(customer)]).update(
        from_address=sentinel_email,
        to_addresses='',
        cc_addresses='',
        subject='[redacted]',
        body_text='',
        body_html='',
        thread_key=sentinel_email,
        customer=None,
    )
    _about(Interaction, customer).delete()
    _about(CrmTask, customer).delete()
    _chats(customer).delete()
    _leads(customer).delete()
    CustomerNote.objects.filter(customer=customer).delete()
    Deal.objects.filter(primary_contact=customer).update(primary_contact=None)
