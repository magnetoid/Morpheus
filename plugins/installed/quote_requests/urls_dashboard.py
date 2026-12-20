"""Quote request pages under /dashboard/quote-requests/ (the list is a DashboardPage)."""

from __future__ import annotations

from django.urls import path

from plugins.installed.quote_requests import dashboard

app_name = 'quote_requests_dashboard'

urlpatterns = [
    path('<uuid:request_id>/', dashboard.request_detail, name='detail'),
    path('<uuid:request_id>/close/', dashboard.request_close, name='close'),
]
