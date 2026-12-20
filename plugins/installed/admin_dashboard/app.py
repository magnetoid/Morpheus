from morpheus.app import Plugin
from morpheus.core import events


class AdminDashboardPlugin(Plugin):
    name = 'admin_dashboard'
    label = 'Admin Dashboard (shadcn/ui)'
    version = '1.0.0'
    description = 'Modern merchant dashboard built with Tailwind CSS and shadcn/ui components.'
    has_models = False

    def ready(self):
        # Register dashboard URLs under /dashboard/ prefix
        self.register_urls('plugins.installed.admin_dashboard.urls', prefix='dashboard/')
        # Surface "a new Morpheus version is available" (from the daily
        # core.tasks.check_for_updates cache) in the dashboard activity feed.
        self.register_hook(events.ACTIVITY_FEED, self.on_activity_feed, priority=95)
        # "Edit this product / category / collection" in the shop's staff bar.
        self.register_hook(events.STOREFRONT_STAFF_BAR, _on_staff_bar, priority=20)
        # Contribution-taxonomy system check: a SettingsPanel with an unknown
        # category (or a DashboardPage with an unknown nav) renders nowhere —
        # fail `manage.py check` instead of hiding the surface silently.
        from plugins.installed.admin_dashboard import checks  # noqa: F401, PLC0415

    def on_activity_feed(self, value, limit=20, **kwargs):
        """Append an "Update available" item when the cached daily update check
        found the deployment behind upstream. No git/network here — reads cache."""
        from django.utils import timezone  # noqa: PLC0415

        from core.updates import cached_update_status, current_view  # noqa: PLC0415

        status = current_view(cached_update_status() or {})
        if status.get('available') == 'yes':
            latest = status.get('latest') or ''
            value.append(
                {
                    'kind': 'update',
                    'icon': 'download',
                    'label': f'Morpheus update available — {latest}'.rstrip(' —'),
                    'hint': (
                        f'running {status.get("current")}'
                        if status.get('source') == 'manifest'
                        else f'{status.get("behind") or 0} commit(s) behind upstream'
                    ),
                    'url': '/dashboard/updates/',
                    'when': timezone.now(),
                }
            )
        components = status.get('components') or []
        if components:
            names = ', '.join(c.get('name', '') for c in components[:3])
            more = f' +{len(components) - 3}' if len(components) > 3 else ''
            value.append(
                {
                    'kind': 'update',
                    'icon': 'package',
                    'label': f'{len(components)} app/theme update(s) available',
                    'hint': f'{names}{more}',
                    'url': '/dashboard/updates/',
                    'when': timezone.now(),
                }
            )
        return value

    def get_config_schema(self):
        return {
            'type': 'object',
            'properties': {
                'theme_mode': {
                    'type': 'string',
                    'enum': ['system', 'light', 'dark'],
                    'default': 'system',
                    'title': 'Default Theme',
                },
                'sidebar_collapsed': {'type': 'boolean', 'default': False},
            },
        }


_EDITORS = {
    'catalog.product': ('Edit this product', 'admin_dashboard:product_edit', 'product_id'),
    'catalog.category': ('Edit this category', 'admin_dashboard:category_edit', 'category_id'),
    'catalog.collection': (
        'Edit this collection',
        'admin_dashboard:collection_edit',
        'collection_id',
    ),
}


# A listing shows many records, so its link is the list staff manage them in.
_LISTS = {
    'product_list': ('Edit products', 'admin_dashboard:products'),
    'search': ('Edit products', 'admin_dashboard:products'),
    'categories': ('Edit categories', 'admin_dashboard:categories'),
}


def _route(request) -> str:
    match = getattr(request, 'resolver_match', None)
    if getattr(match, 'namespace', '') != 'storefront':
        return ''
    return match.url_name or ''


def _on_staff_bar(value, obj=None, request=None, **kwargs):
    """STOREFRONT_STAFF_BAR: the dashboard editor of the product, category or
    collection the page shows, or the list behind a listing page."""
    from django.urls import reverse

    if any(item.get('kind') == 'edit' for item in value or []):
        return value
    editor = _EDITORS.get(obj._meta.label_lower) if obj is not None else None
    if editor is None:
        listing = _LISTS.get(_route(request))
        if listing is None:
            return value
        return [*(value or []), {'kind': 'edit', 'label': listing[0], 'url': reverse(listing[1])}]
    label, name, kwarg = editor
    return [
        *(value or []),
        {'kind': 'edit', 'label': label, 'url': reverse(name, kwargs={kwarg: obj.pk})},
    ]
