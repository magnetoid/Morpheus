"""Importer dashboard views — CSV products import/export + Shopify migration."""

from __future__ import annotations

import logging

from core.authz import require_capability
from core.plain_errors import explain
from morpheus.app.views import HttpResponse, render, staff_member_required

logger = logging.getLogger('morpheus.importers.views')


#: What an import counted, in the merchant's words. An unlisted count is not shown.
_COUNTS = (
    ('product_upserted', 'products saved'),
    ('product_errored', 'products left out'),
    ('variant_created', 'variants created'),
    ('variant_updated', 'variants updated'),
    ('images_queued', 'photos to fetch'),
    ('images_added', 'photos added'),
    ('stock_set', 'stock counts set'),
    ('stock_skipped', 'stock counts skipped'),
    ('stock_errored', 'stock counts not read'),
)


def _outcome(counts: dict) -> str:
    return ', '.join(f'{counts[key]} {label}' for key, label in _COUNTS if counts.get(key))


@staff_member_required
@require_capability('catalog.write')
def csv_index(request):
    from plugins.installed.importers.adapters import csv_products
    from plugins.installed.importers.models import ImportRun

    context = {
        'error': None,
        'summary': None,
        'columns': [
            ('Product', csv_products.PRODUCT_FIELDS),
            ('Options', csv_products.OPTION_FIELDS),
            ('Variant', csv_products.VARIANT_FIELDS),
            ('Photo', csv_products.IMAGE_FIELDS),
            ('Stock, never in the export', csv_products.STOCK_FIELDS),
        ],
    }
    if request.method == 'POST' and request.FILES.get('csv'):
        try:
            rows, context['unknown'] = csv_products.read_rows(request.FILES['csv'].read())
            summary = csv_products.CsvProductImporter(rows=rows).run(started_by=request.user.email)
        except Exception as e:  # noqa: BLE001
            context['error'] = explain(e, 'The file was not imported', say=(ValueError,))
        else:
            context['summary'] = summary
            context['outcome'] = _outcome(summary.counts) or 'The file has no products.'
    context['runs'] = [
        (run, _outcome(run.counts)) for run in ImportRun.objects.filter(source='csv')[:5]
    ]
    return render(request, 'importers/csv.html', context)


@staff_member_required
@require_capability('catalog.read')
def csv_export(request):
    from plugins.installed.importers.adapters.csv_products import export_products_csv

    body = export_products_csv()
    resp = HttpResponse(body, content_type='text/csv')
    resp['Content-Disposition'] = 'attachment; filename="morpheus-products.csv"'
    return resp


@staff_member_required
@require_capability('catalog.write')
def shopify_index(request):
    """One-click Shopify migration: shop + admin API token → import.

    Synchronous for now — works for stores with up to a few thousand
    products. Larger stores should run via the management command in
    a Celery task; this view is the friction-free path for everything
    smaller. Fail-soft: any exception is captured and shown in the UI
    so the merchant always sees an outcome.
    """
    summary = None
    error = ''
    form_data = {
        'shop': request.POST.get('shop', '') if request.method == 'POST' else '',
        'token': '',
        'import_products': True,
        'import_customers': True,
        'import_orders': True,
    }
    if request.method == 'POST':
        from plugins.installed.importers.adapters.shopify import ShopifyImporter

        shop = (request.POST.get('shop') or '').strip()
        token = (request.POST.get('token') or '').strip()
        what_products = request.POST.get('import_products') == 'on'
        what_customers = request.POST.get('import_customers') == 'on'
        what_orders = request.POST.get('import_orders') == 'on'
        form_data.update(
            {
                'shop': shop,
                'import_products': what_products,
                'import_customers': what_customers,
                'import_orders': what_orders,
            }
        )

        if not shop or not token:
            error = 'Shop name and admin API token are required.'
        elif not (what_products or what_customers or what_orders):
            error = 'Pick at least one entity type to import.'
        else:
            shop = shop.replace('https://', '').replace('http://', '')
            shop = shop.split('.myshopify.com')[0].rstrip('/')
            try:
                importer = ShopifyImporter(shop=shop, token=token)
                # Honour the merchant's checkboxes by short-circuiting
                # the iterators they don't want to run.
                if not what_products:
                    importer.iter_products = lambda: iter([])
                if not what_customers:
                    importer.iter_customers = lambda: iter([])
                if not what_orders:
                    importer.iter_orders = lambda: iter([])
                summary = importer.run(
                    started_by=(
                        request.user.email if request.user.is_authenticated else 'shopify-import'
                    ),
                )
            except Exception as e:  # noqa: BLE001 — surface everything in the UI
                error = explain(e, 'The import stopped', say=(ValueError,))
    return render(
        request,
        'importers/shopify.html',
        {
            'summary': summary,
            'error': error,
            'form_data': form_data,
        },
    )
