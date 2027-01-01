"""Dashboard-specific template helpers.

Two inclusion tags:
- ``{% sparkline series stroke=… %}`` — tiny SVG line chart for KPI tiles.
- ``{% filter_chips request param=label … %}`` — renders an "Active
  filters" row of removable pills based on the current ``request.GET``.
  Each chip's × link drops just that one param while keeping the rest.
"""

# ruff: noqa: PLC0415, S308
# Inline `from django.urls import reverse` is per-function to avoid
# module-import overhead in tags that never run. mark_safe() is applied
# only to internally-built HTML strings (no user input).

from __future__ import annotations

from django import template
from django.http import QueryDict
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def option_label(value) -> str:
    """A setting's stored choice in words: ``each_parcel`` is "Each parcel".

    A name with digits, capitals or other signs (a model, a region code) is shown as it is.
    """
    text = str(value)
    if len(text) < 3 or not text.replace('_', '').isalpha() or text != text.lower():
        return text
    return text.replace('_', ' ').capitalize()


@register.inclusion_tag('admin_dashboard/_sparkline.html')
def sparkline(series, width: int = 120, height: int = 28, stroke: str = ''):
    """Render an inline-SVG sparkline.

    `series` — list of numbers, oldest → newest.
    `stroke` — optional colour. The home view passes the metric's
    `trend` ('up' | 'down' | 'flat'); we map that to a CSS variable.
    """
    nums = [float(x or 0) for x in (series or [])]
    if len(nums) < 2:
        return {'series': nums, 'series_points': '', 'series_max': 0}
    mx = max(nums)
    if mx <= 0:
        return {'series': nums, 'series_points': '', 'series_max': 0}
    n = len(nums)
    step = width / (n - 1)
    pts = []
    for i, v in enumerate(nums):
        x = round(i * step, 2)
        # SVG y-axis grows downward; invert + 2px padding so the line
        # never grazes the top/bottom edge.
        y = round(height - 2 - (v / mx) * (height - 4), 2)
        pts.append(f'{x},{y}')
    stroke_color = {
        'up': 'var(--success)',
        'down': 'var(--danger)',
        'flat': 'var(--text-muted)',
    }.get(stroke, stroke or 'var(--text-muted)')
    return {
        'series': nums,
        'series_points': ' '.join(pts),
        'series_max': mx,
        'width': width,
        'height': height,
        'stroke': stroke_color,
    }


@register.simple_tag(takes_context=True)
def sort_link(context, field, label):
    """Render a sortable column header.

    Usage in a `<th>`::

        <th>{% sort_link "total" "Total" %}</th>

    The link's URL flips ``?dir=`` if `field` already matches the current
    sort, otherwise sets ``?sort=field&dir=asc``. Always drops `page=`
    so changing sort returns to page 1. The chevron next to the label
    reflects the current direction (▲ asc, ▼ desc, faded ⇅ when
    inactive).
    """
    request = context.get('request')
    cur_sort = context.get('sort') or ''
    cur_dir = context.get('dir') or 'asc'

    base = QueryDict(mutable=True)
    if request is not None:
        for k, v in request.GET.lists():
            for vv in v:
                base.appendlist(k, vv)
    base.pop('page', None)
    base['sort'] = field
    if cur_sort == field:
        base['dir'] = 'asc' if cur_dir == 'desc' else 'desc'
    else:
        base['dir'] = 'asc'
    href = (request.path if request else '') + '?' + base.urlencode()

    if cur_sort == field:
        chevron = '▲' if cur_dir == 'asc' else '▼'
        chev_color = 'var(--text)'
    else:
        chevron = '⇅'
        chev_color = 'var(--text-subtle)'

    return mark_safe(
        f'<a href="{href}" class="inline-flex items-center gap-1" '
        f'style="color: inherit;">'
        f'{label}<span style="font-size:.75em; color:{chev_color};">{chevron}</span>'
        f'</a>'
    )


@register.inclusion_tag('admin_dashboard/_tabs.html', takes_context=True)
def index_tabs(context, param, choices, counts=None, queue=None):
    """Render an underlined tab strip for an index page status filter.

    Usage::

        {% index_tabs param="status" choices=status_choices counts=status_counts %}

    `param` is the GET key the tabs control (e.g. "status").
    `choices` is an iterable of `(value, label)` pairs. The first entry is
    typically `("", "All")` — the empty value means "no filter".
    `counts` is an optional `{value: int}` dict used to render a small
    pill next to each label. Pass `None` to omit counts.
    `queue` is one more tab after the first, for rows that wait whatever their
    `param` says: `{param, value, label, count}`. It and the others replace
    each other.

    Each tab's href clones `request.GET`, replaces `param`, and **drops
    `page=`** — so flipping tabs returns to page 1 instead of stranding
    the user on page 17 of a now-shorter list.
    """
    request = context.get('request')
    tabs = []
    current = (request.GET.get(param, '') if request else '') or ''
    base_get = QueryDict(mutable=True)
    if request is not None:
        for k, v in request.GET.lists():
            for vv in v:
                base_get.appendlist(k, vv)
    in_queue = bool(queue and request and request.GET.get(queue['param']))
    for value, label in choices:
        params = base_get.copy()
        params.pop('page', None)
        if queue:
            params.pop(queue['param'], None)
        if value:
            params[param] = value
        else:
            params.pop(param, None)
        qs = params.urlencode()
        href = (request.path if request else '') + (('?' + qs) if qs else '')
        count = None
        if counts is not None and value:
            count = counts.get(value, 0)
        elif counts is not None and not value:
            count = sum(counts.values()) if counts else 0
        tabs.append(
            {
                'label': label,
                'value': value,
                'count': count,
                'active': current == value and not in_queue,
                'href': href,
            }
        )
    if queue:
        params = base_get.copy()
        for name in ('page', 'sort', 'dir', param):
            params.pop(name, None)
        params[queue['param']] = queue['value']
        tabs.insert(
            1,
            {
                'label': queue['label'],
                'value': queue['value'],
                'count': queue['count'],
                'active': in_queue and request.GET[queue['param']] == queue['value'],
                'href': f'{request.path if request else ""}?{params.urlencode()}',
            },
        )
    return {'tabs': tabs}


@register.inclusion_tag('admin_dashboard/_row_actions.html', takes_context=True)
def order_row_actions(context, order):
    """Per-row overflow menu for an Order. Reuses `orders_bulk` for
    state transitions so we don't double-implement the FSM logic.
    """
    from django.urls import reverse

    from plugins.installed.orders.cancellation import STAFF_CANCELLABLE

    detail_url = reverse('admin_dashboard:order_detail', args=[order.order_number])
    # The list travels along, so a link or an action comes back to it.
    within = f'?{context["list_query"]}' if context.get('list_query') else ''
    detail_url += within
    bulk_url = reverse('admin_dashboard:orders_bulk') + within
    actions = []
    if getattr(order, 'ready_to_ship', False):
        actions.append(
            {
                'label': 'Ship',
                'aria': f'Ship order #{order.order_number}',
                'url': reverse('admin_dashboard:order_fulfill', args=[order.order_number]) + within,
                'inline': True,
                'modal': True,
                'text': True,
            }
        )
    actions.append({'label': 'View', 'url': detail_url, 'icon': 'eye'})
    if getattr(order, 'payment_status', '') not in ('paid', 'partially_refunded', 'refunded'):
        actions.append(
            {
                'label': 'Mark paid',
                'url': bulk_url,
                'method': 'post',
                'icon': 'check',
                'confirm': f'Mark order #{order.order_number} as paid?',
                'hidden_inputs': {'action': 'mark_paid', 'ids': str(order.id)},
            }
        )
    # The status alone (no query per row): a fulfilled order with a parcel on its
    # way is refused by the bulk action, which says so.
    if getattr(order, 'status', '') in STAFF_CANCELLABLE:
        actions.append(
            {
                'label': 'Cancel',
                'url': bulk_url,
                'method': 'post',
                'icon': 'x',
                'danger': True,
                'confirm': f"Cancel order #{order.order_number}? This can't be undone.",
                'hidden_inputs': {'action': 'cancel', 'ids': str(order.id)},
            }
        )
    return {'actions': actions, 'csrf_token': context.get('csrf_token', '')}


@register.inclusion_tag('admin_dashboard/_sort_menu.html', takes_context=True)
def sort_menu(context, *choices):
    """The list's orders as one menu in its toolbar, for a column the table does
    not show (the header links sort only the columns drawn).

        {% sort_menu "Newest first:-created_at" "Name A to Z:name" %}

    Each choice is ``label:field``, a leading ``-`` for descending. Links keep
    the list's other filters and return to page 1.
    """
    current = (context.get('sort') or '', context.get('dir') or 'asc')
    rest = context.get('qs_without_sort') or ''
    items, shown = [], ''
    for choice in choices:
        label, _, order = choice.rpartition(':')
        field, direction = order.lstrip('-'), 'desc' if order.startswith('-') else 'asc'
        active = (field, direction) == current
        if active:
            shown = label
        query = f'sort={field}&dir={direction}'
        items.append(
            {'label': label, 'href': f'?{rest}&{query}' if rest else f'?{query}', 'active': active}
        )
    return {'items': items, 'shown': shown or 'Sort'}


@register.inclusion_tag('admin_dashboard/_row_actions.html', takes_context=True)
def product_row_actions(context, product):
    """Per-row actions for a Product: Edit as an icon on the row (`inline: True`),
    Archive (or Restore) and Delete in the row's menu, each behind a confirm
    dialog. Three icons a row, one of them Delete, were noise on every line."""
    from django.urls import reverse

    edit_url = reverse('admin_dashboard:product_edit', args=[product.id])
    archive_url = reverse('admin_dashboard:product_archive', args=[product.id])
    delete_url = reverse('admin_dashboard:product_delete', args=[product.id])
    is_archived = getattr(product, 'status', '') == 'archived'
    actions = [
        {'label': 'Edit', 'url': edit_url, 'icon': 'pencil', 'inline': True},
        {
            'label': 'Restore' if is_archived else 'Archive',
            'url': archive_url,
            'method': 'post',
            'icon': 'rotate-ccw' if is_archived else 'archive',
            'confirm': (
                f'Restore "{product.name}" to active?'
                if is_archived
                else f'Archive "{product.name}"? It won\'t be visible on the storefront.'
            ),
        },
        {
            'label': 'Delete',
            'url': delete_url,
            'method': 'post',
            'icon': 'trash-2',
            'danger': True,
            'confirm': f'Delete "{product.name}"? This can\'t be undone.',
        },
    ]
    return {'actions': actions, 'csrf_token': context.get('csrf_token', '')}


@register.inclusion_tag('admin_dashboard/_row_actions.html', takes_context=True)
def customer_row_actions(context, customer):
    """Per-row overflow menu for a Customer/contact row.

    `customer` is the dict shape produced by `customers_list` (id, email,
    …) — not a Customer model instance — so we read fields via dict get.
    """
    from django.urls import reverse

    cid = customer.get('id') if isinstance(customer, dict) else customer.id
    email = customer.get('email') if isinstance(customer, dict) else customer.email
    edit_url = reverse('admin_dashboard:customer_edit', args=[cid])
    bulk_url = reverse('admin_dashboard:customers_bulk')
    actions = [
        {'label': 'Edit', 'url': edit_url, 'icon': 'pencil'},
    ]
    if email:
        actions.append({'label': 'Email', 'url': f'mailto:{email}', 'icon': 'mail'})
    actions.append(
        {
            'label': 'Delete',
            'url': bulk_url,
            'method': 'post',
            'icon': 'trash-2',
            'danger': True,
            'confirm': f"Delete {email or 'this contact'}? This can't be undone.",
            'hidden_inputs': {'action': 'delete', 'ids': str(cid)},
        }
    )
    return {'actions': actions, 'csrf_token': context.get('csrf_token', '')}


@register.simple_tag(takes_context=True)
def dashboard_card_list(context, section):
    """The cards for a section's landing page (admin_dashboard/cards.py),
    drawn by ``admin_dashboard/_cards.html``::

        {% dashboard_card_list "products" as hub_cards %}
        {% include "admin_dashboard/_cards.html" with cards=hub_cards %}
    """
    from plugins.installed.admin_dashboard.cards import cards_for

    return cards_for(section, context.get('request'))


@register.simple_tag(takes_context=True)
def flash_messages(context):
    """The request's messages-framework messages, which the shell shows as toasts.

    Read from the request, never the ``messages`` context variable: a view that
    names its own list ``messages`` (the CRM inbox's emails did) replaces it, and
    the shell drew one empty toast per email.
    """
    from django.contrib.messages import get_messages

    request = context.get('request')
    return get_messages(request) if request is not None else []


@register.simple_tag
def get_ai_page_help():
    try:
        from core.models import StoreSettings

        return StoreSettings.get('ai_page_help', False)
    except Exception:
        import logging

        logging.getLogger('morpheus.admin').warning(
            'get_ai_page_help: StoreSettings load failed; defaulting off',
            exc_info=True,
        )
        return False


@register.simple_tag(takes_context=True)
def dashboard_page_help(context):
    """The current page's Help link, ``{'url', 'label', 'title'}``, or None.

    The shell asks through DASHBOARD_PAGE_HELP and the help app answers, so the
    shell links no app page itself and every link leaves with the help app.
    """
    request = context.get('request')
    if request is None:
        return None
    try:
        from morpheus.core import MorpheusEvents, hook_registry
        from plugins.installed.admin_dashboard import navigation

        link = hook_registry.filter(
            MorpheusEvents.DASHBOARD_PAGE_HELP,
            value=None,
            app=navigation.current_app(request),
            request=request,
        )
    except Exception:  # noqa: BLE001 — a Help link never breaks a page
        import logging

        logging.getLogger('morpheus.admin').warning('dashboard_page_help failed', exc_info=True)
        return None
    return link if isinstance(link, dict) and link.get('url') else None


@register.inclusion_tag('admin_dashboard/_breadcrumb_trail.html', takes_context=True)
def breadcrumb(context, *crumbs):
    """The page's breadcrumb: its place in the menu, then what the page adds below it.

    ``{% breadcrumb %}`` adds the view's ``breadcrumb_trail``. A template that adds its
    own passes label and link in turn, the page itself last, without a link:
    ``{% breadcrumb order.order_number order_url "Refund" %}``.
    """
    from plugins.installed.admin_dashboard.context_processors import page_trail

    request = context.get('request')
    if request is None:
        return {'trail': context.get('breadcrumb_trail')}
    written = context.get('breadcrumb_trail')
    if crumbs:
        *parents, last = crumbs
        written = [
            {'label': str(label), 'url': url}
            for label, url in zip(parents[::2], parents[1::2], strict=True)
        ]
        written.append({'label': str(last)})
    try:
        trail = page_trail(request, written)
    except Exception:  # noqa: BLE001 — a breadcrumb never breaks a page
        import logging

        logging.getLogger('morpheus.admin').warning(
            'breadcrumb failed for %s', request.path, exc_info=True
        )
        trail = written or []
    # Home is the Dashboard crumb itself, so it shows none.
    return {'trail': trail if len(trail) > 1 else []}


@register.inclusion_tag('admin_dashboard/_filter_chips.html', takes_context=True)
def filter_chips(context, **labels):
    """Render chips for any request.GET param that has a non-empty value.

    Usage::

        {% filter_chips q="Search" status="Status" source="Source" %}

    Each kwarg maps a query-string key → display label. Display value
    comes from ``request.GET[key]`` verbatim. The "remove" link
    rebuilds the URL without that one param, preserving the rest.
    """
    request = context.get('request')
    if request is None:
        return {'chips': []}
    chips = []
    for key, label in labels.items():
        raw = (request.GET.get(key) or '').strip()
        if not raw:
            continue
        # Build remove URL: same path + GET minus this key.
        rest = QueryDict(mutable=True)
        for k, v in request.GET.items():
            if k != key and v:
                rest[k] = v
        qs = rest.urlencode()
        remove_url = request.path + (('?' + qs) if qs else '')
        chips.append(
            {
                'label': label,
                'value': raw,
                'remove_url': remove_url,
            }
        )
    return {'chips': chips}


@register.filter
def event_label(value) -> str:
    """An order event code as words: ORDER_PAYMENT_RECEIVED -> "Payment received"."""
    text = str(value or '').strip()
    if text.upper().startswith('ORDER_'):
        text = text[len('ORDER_') :]
    text = text.replace('_', ' ').replace('.', ' ').strip().lower()
    return text[:1].upper() + text[1:] if text else ''


@register.filter
def email_name(value) -> str:
    """An address's name part, for a staff member with no name: the account button
    showed "dashadmin@example...." cut off. Anything else is returned as it is."""
    text = str(value or '')
    return text.split('@', 1)[0] if '@' in text else text


@register.filter
def badge_count(value) -> str:
    """A nav badge number, capped: 1145 unread reads as "99+", not a wall of digits."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return str(value or '')
    return '99+' if n > 99 else str(n)
