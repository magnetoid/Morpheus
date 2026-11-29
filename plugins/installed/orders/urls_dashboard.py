"""Orders' own dashboard routes (mounted under /dashboard/order-items/)."""

from __future__ import annotations

from django.urls import path

from plugins.installed.orders import views_dashboard

app_name = 'orders_dashboard'

urlpatterns = [
    path('<str:order_number>/edit/', views_dashboard.order_edit, name='order_edit'),
]
