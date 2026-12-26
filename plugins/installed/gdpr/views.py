"""Self-service GDPR data-rights pages, owned by the gdpr plugin.

Routed at the site root via ``register_urls(prefix='')``:

  /account/privacy/      — privacy hub (tiles: export, delete, cookie prefs).
  /account/data-export/  — Art. 15: streams a ZIP of the customer's data.
  /account/delete/       — Art. 17: email-confirmed account anonymisation.

Every view runs ``gdpr_required()`` first, so all three 404 when the store
turns the GDPR master switch off. The heavy lifting (build the export dict /
scrub PII) is delegated to ``customers.services`` — this plugin only adds the
self-service surface + the ``DataRequest`` audit row.
"""

from __future__ import annotations

import logging

from core.auth.verified import is_verified
from morpheus.app.views import render
from plugins.installed.gdpr.services import gdpr_required

logger = logging.getLogger('morpheus.gdpr')


def _login_required(request, target):
    if not request.user.is_authenticated:
        from morpheus.app.views import redirect

        return redirect(f'/auth/login/?next={target}')
    return None


def account_privacy(request):
    """Privacy hub — links out to export, delete, and cookie preferences."""
    gdpr_required()
    redirect_resp = _login_required(request, '/account/privacy/')
    if redirect_resp is not None:
        return redirect_resp
    return render(request, 'gdpr/account_privacy.html', {'user': request.user})


def account_data_export(request):
    """GDPR Art. 15 — right to access.

    GET renders a confirmation page. POST builds a ZIP of JSON files (one per
    data category, assembled by ``gather_customer_data`` through the
    CUSTOMER_DATA_EXPORT filter — disabled plugins drop out) and streams it.
    """
    gdpr_required()
    redirect_resp = _login_required(request, '/account/data-export/')
    if redirect_resp is not None:
        return redirect_resp
    if request.method == 'POST':
        import io  # noqa: PLC0415
        import json  # noqa: PLC0415
        import zipfile  # noqa: PLC0415
        from datetime import date  # noqa: PLC0415

        from django.http import HttpResponse  # noqa: PLC0415
        from django.utils import timezone  # noqa: PLC0415

        from plugins.installed.customers.services import gather_customer_data  # noqa: PLC0415
        from plugins.installed.gdpr.models import DataRequest  # noqa: PLC0415

        data_by_filename = gather_customer_data(request.user)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            for filename, payload in data_by_filename.items():
                zf.writestr(filename, json.dumps(payload, indent=2, default=str))

        DataRequest.objects.create(
            kind='export',
            status='completed',
            customer=request.user,
            email=(request.user.email or '').lower(),
            completed_at=timezone.now(),
        )

        resp = HttpResponse(buf.getvalue(), content_type='application/zip')
        fname = f'my-data-{request.user.pk}-{date.today().isoformat()}.zip'
        resp['Content-Disposition'] = f'attachment; filename="{fname}"'
        return resp
    return render(
        request,
        'gdpr/account_data_export.html',
        {'user': request.user, 'email_confirmed': is_verified(request.user)},
    )


def _still_open(customer) -> list[str]:
    """What the store owes them that needs their details, unless it is set not to wait."""
    from morpheus.core import MorpheusEvents, hook_registry  # noqa: PLC0415
    from plugins.registry import app_registry  # noqa: PLC0415

    app = app_registry.get('gdpr')
    if app is not None and not app.get_config_value('deletion_waits', True):
        return []
    return hook_registry.filter(MorpheusEvents.CUSTOMER_ERASURE_BLOCKERS, [], customer=customer)


def _erase(customer) -> bool:
    """Erase the whole of it, or none of it and say so.

    An app that cannot finish raises, everything is rolled back, and the request stays
    in the record as pending: Art. 12(3) gives the store a month to finish it.
    """
    from django.db import transaction  # noqa: PLC0415
    from django.utils import timezone  # noqa: PLC0415

    from plugins.installed.customers.models import Customer  # noqa: PLC0415
    from plugins.installed.customers.services import anonymise_customer  # noqa: PLC0415
    from plugins.installed.gdpr.models import DataRequest  # noqa: PLC0415

    asked = DataRequest.objects.create(
        kind='erasure', customer=customer, email=(customer.email or '').lower()
    )
    try:
        with transaction.atomic():
            # A copy: a rollback leaves the instance in memory already renamed.
            anonymise_customer(Customer.objects.get(pk=customer.pk))
            asked.status, asked.completed_at = 'completed', timezone.now()
            asked.save(update_fields=['status', 'completed_at'])
    except Exception:  # noqa: BLE001 — whatever stopped it, the person must hear of it
        logger.exception('gdpr: an erasure failed and was rolled back (request %s)', asked.pk)
        return False
    return True


def account_delete(request):
    """GDPR Art. 17 — right to be forgotten.

    GET renders a destructive-action confirmation page. POST requires the user
    to type their own email back, records the request, then anonymises the
    account (``anonymise_customer``), logs them out, and redirects home.
    """
    gdpr_required()
    redirect_resp = _login_required(request, '/account/delete/')
    if redirect_resp is not None:
        return redirect_resp
    error = None
    if request.method == 'POST':
        from django.contrib import messages  # noqa: PLC0415
        from django.contrib.auth import logout  # noqa: PLC0415
        from django.shortcuts import redirect as _redirect  # noqa: PLC0415

        typed = (request.POST.get('confirm_email') or '').strip().lower()
        if typed != (request.user.email or '').lower():
            error = "That email doesn't match the one on your account."
        elif request.user.is_staff or request.user.is_superuser:
            error = (
                'This account works in the store, so it cannot be deleted here. Ask the '
                "store's owner to close it."
            )
        elif waiting := _still_open(request.user):
            error = (
                f'We still need your details: {", and ".join(waiting)}. Nothing was deleted. '
                'Try again afterwards, or contact us to cancel first.'
            )
        elif not _erase(request.user):
            error = (
                'Something stopped us from deleting everything, so nothing was deleted. '
                'We have your request and will finish it. Please contact us if you do '
                'not hear from us.'
            )
        else:
            logout(request)
            messages.success(
                request,
                'Your account is gone. Your reviews and orders have been '
                "anonymised. We're sorry to see you go.",
            )
            return _redirect('/')
    return render(
        request,
        'gdpr/account_delete.html',
        {'user': request.user, 'error': error, 'email_confirmed': is_verified(request.user)},
    )
