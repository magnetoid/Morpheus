"""CRM dashboard views."""

from __future__ import annotations

import logging
import re

from core.authz import require_capability
from core.plain_errors import explain
from morpheus.app.views import render, staff_member_required
from plugins import dashboard_search as ds

logger = logging.getLogger('morpheus.crm.views')


@staff_member_required
@require_capability('crm.read')
def crm_home(request):
    from django.utils import timezone

    from plugins.installed.crm.models import CrmTask, Deal, Interaction, Lead

    open_leads = Lead.objects.exclude(status__in=Lead.CLOSED_STATUSES).count()
    open_tasks = CrmTask.objects.filter(completed_at__isnull=True).count()
    overdue_tasks = CrmTask.objects.filter(
        completed_at__isnull=True, due_at__lt=timezone.now()
    ).count()
    open_deals = Deal.objects.filter(closed_at__isnull=True).count()
    recent = Interaction.objects.all().order_by('-occurred_at')[:15]

    return render(
        request,
        'crm/home.html',
        {
            'metrics': {
                'open_leads': open_leads,
                'open_tasks': open_tasks,
                'overdue_tasks': overdue_tasks,
                'open_deals': open_deals,
            },
            'recent_interactions': recent,
            'active_nav': 'crm',
        },
    )


@staff_member_required
@require_capability('crm.read')
def leads_list(request):
    # Sibling-app import, declared in the manifest's `requires`: the shell's
    # paging helper keeps ?q= and ?status= on every page link.
    from plugins.installed.admin_dashboard.views_split._shared import paginate_and_sort
    from plugins.installed.crm.contacts import leads_matching
    from plugins.installed.crm.models import Lead

    search = request.GET.get('q', '').strip()[:80]
    status = request.GET.get('status', '').strip()
    matching = leads_matching(search)
    counts = {key: matching.filter(status=key).count() for key, _ in Lead.STATUS_CHOICES}
    status_tabs = [
        {'value': '', 'label': 'All', 'count': sum(counts.values())},
        {
            'value': 'open',
            'label': 'Open',
            'count': sum(c for key, c in counts.items() if key not in Lead.CLOSED_STATUSES),
        },
    ] + [{'value': key, 'label': label, 'count': counts[key]} for key, label in Lead.STATUS_CHOICES]
    if status == 'open':
        matching = matching.exclude(status__in=Lead.CLOSED_STATUSES)
    elif status in counts:
        matching = matching.filter(status=status)
    else:
        status = ''
    page_obj, paging_ctx = paginate_and_sort(
        request,
        matching,
        default_sort='-created_at',
        allowed_sorts=('email', 'source', 'status', 'score', 'created_at'),
    )
    return render(
        request,
        'crm/leads.html',
        {
            'leads': page_obj.object_list,
            'search': search,
            'status_filter': status,
            'status_tabs': status_tabs,
            'active_nav': 'crm',
            **paging_ctx,
        },
    )


@staff_member_required
@require_capability('crm.read')
def pipeline_board(request):
    from plugins.installed.crm.models import Deal, Pipeline

    pipeline = Pipeline.objects.filter(is_default=True).first() or Pipeline.objects.first()
    open_deals = ds.only(request, Deal.objects.filter(closed_at__isnull=True))
    if getattr(request, 'search_only', False):  # the board the deal is on
        pipeline = open_deals.first().pipeline
    stages = []
    if pipeline:
        for stage in pipeline.stages.all().order_by('order'):
            deals = list(
                open_deals.filter(pipeline=pipeline, stage=stage)
                .select_related('account', 'owner')
                .order_by('-created_at')[:50]
            )
            stages.append({'stage': stage, 'deals': deals})
    return render(
        request,
        'crm/pipeline.html',
        {
            'pipeline': pipeline,
            'stages': stages,
            'active_nav': 'crm',
        },
    )


@staff_member_required
@require_capability('crm.read')
def tasks_list(request):
    from django.utils import timezone

    from plugins.installed.crm.models import CrmTask

    rows = CrmTask.objects.filter(completed_at__isnull=True).order_by('due_at')
    due = request.GET.get('due') == '1'
    if due:
        rows = rows.filter(due_at__lte=timezone.now())
    open_tasks = ds.only(request, rows)[:200]
    return render(request, 'crm/tasks.html', {'tasks': open_tasks, 'due': due, 'active_nav': 'crm'})


# ── Inbox (IMAP/SMTP) ─────────────────────────────────────────────────────────


def on_today(value, **kwargs):
    """DASHBOARD_TODAY: unread conversations, chats and follow-ups that are due."""
    from django.utils import timezone

    from core.today import item, plural
    from plugins.installed.crm.models import ChatThread, CrmTask, MailMessage

    n = ChatThread.objects.filter(unread_staff__gt=0).count()
    value.append(
        item(
            'crm.chats',
            plural(n, 'chat to answer', 'chats to answer'),
            n,
            '/dashboard/crm/chat/?status=unread',
            capability='crm.write',
            tone='warn',
            icon='message-circle',
        )
    )
    # Conversations, as the inbox lists them, not messages.
    n = _unread_conversations(MailMessage.objects.filter(removed_at__isnull=True))
    value.append(
        item(
            'crm.mail',
            plural(n, 'unread email', 'unread emails'),
            n,
            '/dashboard/crm/inbox/?unread=1',
            capability='crm.write',
            icon='mail',
        )
    )
    n = CrmTask.objects.filter(completed_at__isnull=True, due_at__lte=timezone.now()).count()
    value.append(
        item(
            'crm.tasks',
            plural(n, 'follow-up due', 'follow-ups due'),
            n,
            '/dashboard/crm/tasks/?due=1',
            capability='crm.read',
            icon='clipboard-list',
        )
    )
    return value


@staff_member_required
@require_capability('crm.write')
def inbox_list(request):
    """Latest messages across every connected mail account."""
    from morpheus.app.views import redirect
    from plugins.installed.crm.models import MailAccount, MailMessage

    if request.method == 'POST' and request.POST.get('action') == 'sync':
        from django.contrib import messages as flash

        from plugins.installed.crm.inbox import fetch_all_active

        try:
            fetched = sum(fetch_all_active().values())
        except Exception:  # noqa: BLE001
            fetched = None
        failed = [
            a.label for a in MailAccount.objects.filter(is_active=True).exclude(last_error='')
        ]
        if fetched is None or failed:
            flash.error(
                request,
                f'Could not check {", ".join(failed) or "the mailboxes"}. '
                'The error is on Mail accounts.',
            )
        else:
            flash.success(request, f'{fetched} new message(s).')
        return redirect('/dashboard/crm/inbox/')

    accounts = list(MailAccount.objects.all())
    # Mail gone from the server (deleted, archived) leaves the inbox; it stays in
    # its thread and the contact's history.
    qs = (
        MailMessage.objects.filter(removed_at__isnull=True)
        .select_related('account', 'customer')
        .order_by(_mail_time().desc())
    )
    direction = (request.GET.get('dir') or '').lower()
    if direction in ('in', 'out'):
        qs = qs.filter(direction=direction)
    # Each mailbox is a tab; an id that names none shows them all (it used to 500).
    wanted = request.GET.get('account') or ''
    account = next((a for a in accounts if str(a.pk) == wanted), None)
    account_id = str(account.pk) if account else ''
    if account:
        qs = qs.filter(account=account)
    unread_only = request.GET.get('unread') == '1'
    search = (request.GET.get('q') or '').strip()
    matches = qs
    if search:
        from django.db.models import Q

        matches = qs.filter(
            Q(subject__icontains=search)
            | Q(from_address__icontains=search)
            | Q(to_addresses__icontains=search)
            | Q(body_text__icontains=search)
        )
    if unread_only:
        matches = matches.filter(direction='in', is_read=False)
    # Not `messages`: that name belongs to the messages framework's toasts.
    threads = _threads(qs, matches)
    return render(
        request,
        'crm/inbox.html',
        {
            'accounts': accounts,
            'account': account,
            'mailbox_tabs': _mailbox_tabs(accounts, account, direction, search, unread_only),
            'unread_only': unread_only,
            'threads': threads,
            'direction': direction,
            'account_id': account_id,
            'search': search,
            'active_nav': 'crm',
        },
    )


@staff_member_required
@require_capability('crm.write')
def inbox_message(request, message_id):
    """Single-message view + reply form."""
    from morpheus.app.views import HttpResponseRedirect, get_object_or_404
    from plugins.installed.crm.inbox import send_message
    from plugins.installed.crm.mail_render import header_text
    from plugins.installed.crm.models import MailMessage

    msg = get_object_or_404(
        MailMessage.objects.select_related('account', 'customer'),
        pk=message_id,
    )
    # Opening a conversation reads all of it. Read here is read on the server too:
    # pushed now, and by the next poll if this fails, which never undoes it.
    unread = MailMessage.objects.filter(direction='in', is_read=False)
    unread = (
        unread.filter(thread_key=msg.thread_key) if msg.thread_key else unread.filter(pk=msg.pk)
    )
    synced = list(unread.filter(imap_uid__isnull=False).values_list('pk', flat=True))
    unread.filter(pk__in=synced).update(is_read=True, seen_pending=True)
    unread.update(is_read=True)
    if synced:
        from django.db import transaction

        transaction.on_commit(lambda: [_queue_push_read(pk) for pk in synced])
    msg.refresh_from_db(fields=['is_read', 'seen_pending'])

    # A reply goes to the other side: the sender of mail we received, the
    # recipients of mail we sent (not our own address).
    reply_to = msg.from_address if msg.direction == 'in' else msg.to_addresses
    subject_text = header_text(msg.subject)
    reply_subject = (
        subject_text if re.match(r'(re|aw|sv)\s*:', subject_text, re.I) else f'Re: {subject_text}'
    )
    error = ''
    if request.method == 'POST':
        body = (request.POST.get('body') or '').strip()
        subject = (request.POST.get('subject') or '').strip()
        to = (request.POST.get('to') or reply_to or '').strip()
        if not body or not to:
            error = 'Reply needs a recipient and a body.'
        else:
            try:
                send_message(
                    msg.account,
                    to=[a.strip() for a in to.split(',') if a.strip()],
                    subject=subject or reply_subject,
                    body_text=body,
                    in_reply_to=msg.message_id,
                    customer=msg.customer,
                    thread_key=msg.thread_key,
                )
                return HttpResponseRedirect(f'/dashboard/crm/inbox/{msg.pk}/')
            except Exception as e:  # noqa: BLE001
                error = explain(e, 'The email was not sent')

    # Same-thread messages, oldest first; a message without a thread is its own.
    thread = [msg]
    if msg.thread_key:
        thread = list(
            MailMessage.objects.filter(thread_key=msg.thread_key)
            .select_related('account', 'customer')
            .order_by(_mail_time())
        )
        # One email sent to two connected mailboxes is stored once per mailbox
        # (each tab mirrors its own); the thread shows it once.
        seen_ids: set[str] = set()
        kept = []
        for m in thread:
            if m.message_id and m.message_id in seen_ids and m.pk != msg.pk:
                continue
            seen_ids.add(m.message_id)
            kept.append(m)
        thread = kept
    return render(
        request,
        'crm/inbox_message.html',
        {
            'message': msg,
            'thread': thread,
            'reply_to': reply_to,
            'reply_subject': reply_subject,
            'error': error,
            'active_nav': 'crm',
        },
    )


def _queue_push_read(message_pk) -> None:
    """Queue the server-side read; a broker that cannot take it leaves it to the poll."""
    from plugins.installed.crm.tasks import push_read

    try:
        push_read.delay(str(message_pk))
    except Exception as e:  # noqa: BLE001 — seen_pending is stored; the next poll pushes it
        logger.warning('crm: could not queue the read of %s: %s', message_pk, e)


def _mailbox_tabs(
    accounts, current, direction: str, search: str, unread_only: bool = False
) -> list[dict]:
    """The inbox's tabs: every mailbox, then each one, with its unread count.

    A tab keeps the search and direction, so switching mailbox keeps the filter.
    """
    from urllib.parse import urlencode

    from django.db.models import Count

    from plugins.installed.crm.models import MailMessage

    unread = dict(
        MailMessage.objects.filter(direction='in', is_read=False, removed_at__isnull=True)
        .values('account_id')
        .annotate(n=Count('id'))
        .values_list('account_id', 'n')
    )

    def href(account_id: str = '') -> str:
        kept = (
            ('account', account_id),
            ('dir', direction),
            ('q', search),
            ('unread', '1' if unread_only else ''),
        )
        query = {k: v for k, v in kept if v}
        return '/dashboard/crm/inbox/' + (f'?{urlencode(query)}' if query else '')

    tabs = [
        {'label': 'All', 'count': sum(unread.values()), 'active': current is None, 'href': href()}
    ]
    tabs += [
        {
            'label': a.label,
            'count': unread.get(a.pk, 0),
            'active': current is not None and a.pk == current.pk,
            'href': href(str(a.pk)),
        }
        for a in accounts
    ]
    return tabs


@staff_member_required
@require_capability('crm.write')
def inbox_compose(request):
    """Compose a new outbound email."""
    from morpheus.app.views import HttpResponseRedirect
    from plugins.installed.crm.inbox import send_message
    from plugins.installed.crm.models import MailAccount

    accounts = list(MailAccount.objects.filter(is_active=True))
    from_account = request.POST.get('account') or request.GET.get('account') or ''
    error = ''
    if request.method == 'POST':
        try:
            account = MailAccount.objects.get(pk=request.POST.get('account'), is_active=True)
        except (MailAccount.DoesNotExist, ValueError, TypeError):
            account = None
        to = (request.POST.get('to') or '').strip()
        subject = (request.POST.get('subject') or '').strip()
        body = (request.POST.get('body') or '').strip()
        if not account or not to or not body:
            error = 'Pick an account and provide a recipient + body.'
        else:
            try:
                sent = send_message(
                    account,
                    to=[a.strip() for a in to.split(',') if a.strip()],
                    subject=subject,
                    body_text=body,
                )
                return HttpResponseRedirect(f'/dashboard/crm/inbox/{sent.pk}/')
            except Exception as e:  # noqa: BLE001
                error = explain(e, 'The email was not sent')
    return render(
        request,
        'crm/inbox_compose.html',
        {
            'accounts': accounts,
            # Compose from a mailbox's tab sends from that mailbox. One that cannot
            # send (switched off, gone) selects nothing: the browser would otherwise
            # pick the first mailbox and send under another address.
            'from_account': from_account,
            'from_unavailable': bool(from_account)
            and all(str(a.pk) != from_account for a in accounts),
            'error': error,
            'active_nav': 'crm',
        },
    )


@staff_member_required
@require_capability('crm.write')
def inbox_accounts(request):
    """List + create/edit MailAccount records."""
    from morpheus.app.views import HttpResponseRedirect
    from plugins.installed.crm.models import MailAccount

    error = ''
    if request.method == 'POST':
        action = request.POST.get('action') or 'create'
        if action == 'delete':
            MailAccount.objects.filter(pk=request.POST.get('id')).delete()
            return HttpResponseRedirect('/dashboard/crm/inbox/accounts/')
        if action == 'sync':
            from plugins.installed.crm.inbox import fetch_account

            try:
                acc = MailAccount.objects.get(pk=request.POST.get('id'))
                fetch_account(acc)
            except MailAccount.DoesNotExist:
                pass
            return HttpResponseRedirect('/dashboard/crm/inbox/accounts/')

        imap_port = _port(request.POST.get('imap_port'), 993)
        smtp_port = _port(request.POST.get('smtp_port'), 465)
        data = {
            'label': (request.POST.get('label') or '').strip()[:120],
            'email_address': (request.POST.get('email_address') or '').strip(),
            'provider': (request.POST.get('provider') or 'imap').strip(),
            'imap_host': (request.POST.get('imap_host') or '').strip(),
            'imap_port': imap_port,
            'imap_use_ssl': request.POST.get('imap_use_ssl') == 'on',
            'imap_username': (request.POST.get('imap_username') or '').strip(),
            'imap_password': request.POST.get('imap_password') or '',
            'imap_folder': (request.POST.get('imap_folder') or 'INBOX').strip(),
            'sent_folder': (request.POST.get('sent_folder') or '').strip()[:255],
            'smtp_host': (request.POST.get('smtp_host') or '').strip(),
            'smtp_port': smtp_port,
            'smtp_use_ssl': request.POST.get('smtp_use_ssl') == 'on',
            'smtp_use_tls': request.POST.get('smtp_use_tls') == 'on',
            'smtp_username': (request.POST.get('smtp_username') or '').strip(),
            'smtp_password': request.POST.get('smtp_password') or '',
            'is_active': request.POST.get('is_active') == 'on',
        }
        if not (
            data['label'] and data['email_address'] and data['imap_host'] and data['smtp_host']
        ):
            error = 'Label, email, IMAP host, and SMTP host are required.'
        elif imap_port is None or smtp_port is None:
            error = 'Ports are whole numbers, such as 993 and 465.'
        else:
            account_id = (request.POST.get('id') or '').strip()
            if account_id:
                _reset_sync_if_moved(account_id, data)
                MailAccount.objects.filter(pk=account_id).update(
                    **{
                        # Don't overwrite passwords if blank.
                        k: v
                        for k, v in data.items()
                        if not (k.endswith('_password') and not v)
                    }
                )
            else:
                MailAccount.objects.create(**data)
            return HttpResponseRedirect('/dashboard/crm/inbox/accounts/')

    accounts = list(MailAccount.objects.all().order_by('label'))
    edit_id = (request.GET.get('edit') or '').strip()
    edit_account = None
    if edit_id:
        edit_account = next((a for a in accounts if str(a.pk) == edit_id), None)
    return render(
        request,
        'crm/inbox_accounts.html',
        {
            'accounts': accounts,
            'edit_account': edit_account,
            'error': error,
            'active_nav': 'crm',
        },
    )


def _thread_key():
    """What groups mail into a conversation; a message without a key is its own."""
    from django.db.models import Case, CharField, F, Value, When
    from django.db.models.functions import Cast, Concat

    return Case(
        When(thread_key='', then=Concat(Value('id:'), Cast('id', CharField()))),
        default=F('thread_key'),
        output_field=CharField(),
    )


def _unread_conversations(qs) -> int:
    unread = qs.filter(direction='in', is_read=False).order_by().annotate(tk=_thread_key())
    return unread.values('tk').distinct().count()


def _threads(qs, matches=None, limit: int = 100) -> list[dict]:
    """The inbox as conversations: one row per thread, the newest first.

    A thread is the messages sharing a ``thread_key`` (a message without one is its
    own). ``matches`` (a search) picks the threads; each row is still built from the
    whole thread in ``qs``: its newest message, how many there are, whether any
    received one is unread, the mailboxes it is in and a line of the newest text.
    Only the newest message of each row is loaded whole.
    """
    from django.db.models import Count, Max, Q
    from django.utils.html import strip_tags

    from plugins.installed.crm.models import MailMessage

    key = _thread_key()
    keyed = qs.order_by().annotate(tk=key)
    if matches is not None and matches is not qs:
        keyed = keyed.filter(tk__in=matches.order_by().annotate(tk=key).values('tk'))
    grouped = list(
        keyed.values('tk')
        .annotate(
            last=Max(_mail_time()),
            n=Count('id'),
            unread=Count('id', filter=Q(direction='in', is_read=False)),
        )
        .order_by('-last')[:limit]
    )
    if not grouped:
        return []
    latest: dict[str, object] = {}
    mailboxes: dict[str, list[str]] = {}
    rows = (
        keyed.filter(tk__in=[g['tk'] for g in grouped])
        .order_by(_mail_time().desc())
        .values_list('tk', 'pk', 'account__label')
    )
    for tk, pk, label in rows:
        latest.setdefault(tk, pk)
        labels = mailboxes.setdefault(tk, [])
        if label not in labels:
            labels.append(label)
    messages_by_pk = MailMessage.objects.select_related('account', 'customer').in_bulk(
        list(latest.values())
    )
    threads = []
    for g in grouped:
        m = messages_by_pk.get(latest.get(g['tk']))
        if m is None:
            continue
        text = m.body_text or strip_tags(m.body_html or '')
        lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith('>')]
        threads.append(
            {
                'message': m,
                'count': g['n'],
                'unread': g['unread'] > 0,
                'mailboxes': mailboxes.get(g['tk'], []),
                'snippet': ' '.join(' '.join(lines).split())[:140],
            }
        )
    return threads


def _mail_time():
    """When a mail happened: received for mail that came in, sent for mail we sent.

    Ordering by the columns one after another put every sent mail first (sqlite) or
    last (Postgres), because the other column is empty on each kind.
    """
    from django.db.models.functions import Coalesce

    return Coalesce('received_at', 'sent_at', 'created_at')


def _reset_sync_if_moved(account_id, data: dict) -> None:
    """Forget the stored UIDs when an edit points the account at other mail.

    A UID means something only on one server, for one sign-in, in one folder:
    kept across a change, the sync would take the new folder's messages for the
    old ones and mark the old ones removed.
    """
    from plugins.installed.crm.models import MailAccount, MailMessage

    before = MailAccount.objects.filter(pk=account_id).first()
    if before is None:
        return
    moved = any(
        str(getattr(before, field)).strip().lower() != str(data[field]).strip().lower()
        for field in ('imap_host', 'imap_username', 'imap_folder')
    )
    if moved:
        data.update(uid_validity=0, last_uid=0, sent_uid_validity=0, sent_last_uid=0)
        MailMessage.objects.filter(account_id=account_id).update(imap_uid=None, imap_folder='')
    elif (before.sent_folder or '') != data['sent_folder']:
        data.update(sent_uid_validity=0, sent_last_uid=0)
        MailMessage.objects.filter(account_id=account_id, direction='out').update(
            imap_uid=None, imap_folder=''
        )


def _port(value, default: int) -> int | None:
    """A port typed into the mail account form; None when it is not a number."""
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return None
