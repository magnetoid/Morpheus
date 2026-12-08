"""Linda's vendor tools: list the store's vendors and change one (owner, 2026-10-19).

`vendors.update` saves through the dashboard's VendorForm, so the dashboard and
Linda refuse the same things; it writes, so the edge asks the merchant first.
"""

from __future__ import annotations

from morpheus.core import ToolError, ToolResult, tool


@tool(
    name='vendors.list',
    description=(
        "List the store's vendors: name, web address (slug), whether each is active, and "
        'how many active products it has. Pass a query to match a name or address, or '
        'active to see only active (true) or inactive (false) vendors.'
    ),
    scopes=['catalog.read'],
    schema={
        'type': 'object',
        'properties': {
            'query': {'type': 'string', 'description': 'Part of a name or web address.'},
            'active': {'type': 'boolean'},
        },
    },
)
def vendors_list_tool(*, query: str = '', active: bool | None = None) -> ToolResult:
    from django.db.models import Count, Q

    from plugins.installed.catalog.models import Vendor

    qs = Vendor.objects.annotate(
        active_products=Count('products', filter=Q(products__status='active'))
    ).order_by('name')
    if query:
        qs = qs.filter(Q(name__icontains=query) | Q(slug__icontains=query))
    if active is not None:
        qs = qs.filter(is_active=bool(active))
    vendors = [
        {
            'id': str(v.pk),
            'name': v.name,
            'slug': v.slug,
            'is_active': v.is_active,
            'active_products': v.active_products,
        }
        for v in qs[:200]
    ]
    return ToolResult(
        output={'vendors': vendors, 'count': len(vendors)}, display=f'{len(vendors)} vendors.'
    )


@tool(
    name='vendors.update',
    description=(
        "Change a vendor's name, web address (slug), description or whether it is active. "
        'A new web address keeps the old one working: it redirects to the new one. Name the '
        'vendor by its web address or id from vendors.list.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'vendor': {'type': 'string', 'description': "The vendor's web address or id."},
            'name': {'type': 'string'},
            'slug': {'type': 'string', 'description': 'A new web address.'},
            'description': {'type': 'string'},
            'is_active': {'type': 'boolean'},
        },
        'required': ['vendor'],
    },
    requires_approval=True,
)
def vendors_update_tool(
    *,
    vendor: str,
    name: str | None = None,
    slug: str | None = None,
    description: str | None = None,
    is_active: bool | None = None,
) -> ToolResult:
    from plugins.installed.marketplace.forms import VendorForm

    row = _vendor(vendor)
    data = {
        'name': row.name if name is None else name,
        'slug': row.slug if slug is None else slug,
        'description': row.description if description is None else description,
    }
    if row.is_active if is_active is None else bool(is_active):
        data['is_active'] = 'on'
    form = VendorForm(data=data, files={}, instance=row)
    if not form.is_valid():
        raise ToolError(' '.join(str(error) for errors in form.errors.values() for error in errors))
    form.save()
    return ToolResult(
        output={'vendor': row.slug, 'name': row.name, 'is_active': row.is_active},
        display=f'Saved {row.name}.',
    )


@tool(
    name='vendors.balances',
    description=(
        'What the store owes each vendor, what it has paid them so far, and the latest '
        'changes of each balance. A vendor is owed their share once an order is paid.'
    ),
    scopes=['orders.read'],
    schema={'type': 'object', 'properties': {}},
)
def vendors_balances_tool() -> ToolResult:
    from plugins.installed.marketplace.models import VendorPayoutAccount

    rows = [
        {
            'vendor': a.vendor.name,
            'balance': str(a.accrued_balance.amount),
            'currency': str(a.accrued_balance.currency),
            'paid_so_far': str(a.lifetime_paid.amount),
            'latest': [
                {'amount': str(e.amount.amount), 'note': e.note, 'on': e.created_at.isoformat()}
                for e in a.entries.all()[:5]
            ],
        }
        for a in VendorPayoutAccount.objects.select_related('vendor').order_by('vendor__name')[:200]
    ]
    return ToolResult(output={'balances': rows}, display=f'{len(rows)} vendor balances.')


@tool(
    name='vendors.recheck_balances',
    description=(
        "Work every vendor's balance out again from the paid orders, refunds and payouts, and "
        'correct any that is wrong. Pays nobody.'
    ),
    scopes=['orders.write'],
    schema={'type': 'object', 'properties': {}},
    requires_approval=True,
)
def vendors_recheck_balances_tool() -> ToolResult:
    from plugins.installed.marketplace.balances import recheck

    changed = recheck()
    return ToolResult(output={'changed': changed}, display=f'{len(changed)} balances corrected.')


def _vendor(text: str):
    from django.core.exceptions import ValidationError

    from plugins.installed.catalog.models import Vendor

    row = Vendor.objects.filter(slug=text).first()
    if row is None:
        try:
            row = Vendor.objects.filter(pk=text).first()
        except (ValidationError, ValueError):
            row = None
    if row is None:
        raise ToolError(f'No vendor has the address or id {text!r}.')
    return row


def _by_id(model, pk: str, what: str):
    from django.core.exceptions import ValidationError

    try:
        row = model.objects.filter(pk=pk).first()
    except (ValidationError, ValueError):
        row = None
    if row is None:
        raise ToolError(f'No {what} has the id {pk!r}.')
    return row


@tool(
    name='vendors.applications',
    description='People who applied to sell through the store, newest first, with their ids.',
    scopes=['crm.read'],
    schema={
        'type': 'object',
        'properties': {
            'status': {
                'type': 'string',
                'enum': ['submitted', 'reviewing', 'approved', 'rejected'],
            }
        },
    },
)
def vendors_applications_tool(*, status: str = '') -> ToolResult:
    from plugins.installed.marketplace.models import VendorApplication

    qs = VendorApplication.objects.order_by('-submitted_at')
    if status:
        qs = qs.filter(status=status)
    rows = [
        {
            'id': str(a.pk),
            'business': a.business_name,
            'email': a.contact_email,
            'about': a.description[:500],
            'status': a.status,
            'submitted': a.submitted_at.isoformat(),
        }
        for a in qs[:50]
    ]
    return ToolResult(output={'applications': rows}, display=f'{len(rows)} applications.')


@tool(
    name='vendors.decide_application',
    description=(
        'Approve an application to sell through the store (which opens their shop), reject it, '
        'or mark it as being reviewed.'
    ),
    scopes=['catalog.write'],
    schema={
        'type': 'object',
        'properties': {
            'application_id': {'type': 'string'},
            'decision': {'type': 'string', 'enum': ['approve', 'reject', 'review']},
        },
        'required': ['application_id', 'decision'],
    },
    requires_approval=True,
)
def vendors_decide_application_tool(*, application_id: str, decision: str) -> ToolResult:
    from plugins.installed.marketplace.models import VendorApplication
    from plugins.installed.marketplace.services import decide_application

    if decision not in ('approve', 'reject', 'review'):
        raise ToolError('decision must be approve, reject or review')
    application = _by_id(VendorApplication, application_id, 'application')
    vendor = decide_application(application, decision)
    return ToolResult(
        output={'status': application.status, 'vendor': vendor.slug if vendor else None},
        display=f'{application.business_name}: {application.get_status_display().lower()}.',
    )


@tool(
    name='vendors.set_commission',
    description=(
        "Set the commission the store takes from one vendor's sales, in percent. Leave percent "
        "out to use the store's default again. Orders already placed keep theirs."
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'vendor': {'type': 'string', 'description': "The vendor's web address or id."},
            'percent': {'type': 'number', 'minimum': 0, 'maximum': 100},
        },
        'required': ['vendor'],
    },
    requires_approval=True,
)
def vendors_set_commission_tool(*, vendor: str, percent: float | None = None) -> ToolResult:
    from plugins.installed.marketplace.services import commission_percent, set_commission

    row = _vendor(vendor)
    try:
        set_commission(row, percent)
    except ValueError as e:
        raise ToolError(str(e)) from None
    now = commission_percent(row)
    return ToolResult(
        output={'vendor': row.slug, 'commission_percent': str(now)},
        display=f'{row.name} pays {now}% commission.',
    )


@tool(
    name='vendors.payouts',
    description='Payouts vendors asked for, newest first, with their ids and status.',
    scopes=['orders.read'],
    schema={
        'type': 'object',
        'properties': {
            'status': {'type': 'string', 'enum': ['pending', 'processing', 'paid', 'failed']}
        },
    },
)
def vendors_payouts_tool(*, status: str = '') -> ToolResult:
    from plugins.installed.marketplace.models import VendorPayout

    qs = VendorPayout.objects.select_related('vendor')
    if status:
        qs = qs.filter(status=status)
    rows = [
        {
            'id': str(p.pk),
            'vendor': p.vendor.name,
            'amount': str(p.amount.amount),
            'currency': str(p.amount.currency),
            'status': p.status,
            'method': p.method,
            'requested': p.requested_at.isoformat(),
        }
        for p in qs[:50]
    ]
    return ToolResult(output={'payouts': rows}, display=f'{len(rows)} payouts.')


@tool(
    name='vendors.set_payout_status',
    description=(
        'Record what became of a payout a vendor asked for: processing, paid (takes it off '
        'their balance) or failed. Sends no money: the merchant makes the transfer first.'
    ),
    scopes=['orders.write'],
    schema={
        'type': 'object',
        'properties': {
            'payout_id': {'type': 'string'},
            'status': {'type': 'string', 'enum': ['processing', 'paid', 'failed']},
            'reference': {'type': 'string', 'description': "The transfer's own reference."},
        },
        'required': ['payout_id', 'status'],
    },
    requires_approval=True,
)
def vendors_set_payout_status_tool(
    *, payout_id: str, status: str, reference: str = ''
) -> ToolResult:
    from plugins.installed.marketplace.models import VendorPayout
    from plugins.installed.marketplace.services import set_payout_status

    if status not in ('processing', 'paid', 'failed'):
        raise ToolError('status must be processing, paid or failed')
    payout = _by_id(VendorPayout, payout_id, 'payout')
    try:
        payout = set_payout_status(payout, status, external_reference=reference[:200])
    except ValueError as e:
        raise ToolError(str(e)) from None
    return ToolResult(
        output={'vendor': payout.vendor.name, 'status': payout.status},
        display=f'Payout to {payout.vendor.name}: {payout.get_status_display().lower()}.',
    )
