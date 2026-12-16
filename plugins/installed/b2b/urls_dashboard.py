"""B2B dashboard sub-routes (mounted under /dashboard/b2b/).

The list views are contributed via `DashboardPage` and end up under
`/dashboard/apps/b2b/`. The drill-in detail views live here.
"""

from __future__ import annotations

from django.urls import path

from plugins.installed.b2b import dashboard, dashboard_companies, dashboard_quotes

app_name = 'b2b_dashboard'

urlpatterns = [
    path(
        'pricelists/<uuid:pricelist_id>/',
        dashboard.pricelist_detail,
        name='pricelist_detail',
    ),
    path('quotes/<uuid:quote_id>/', dashboard_quotes.quote_detail, name='quote_detail'),
    path('companies/<uuid:account_id>/', dashboard_companies.company_detail, name='company_detail'),
]
