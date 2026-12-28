"""Inventory dashboard routes (mounted under /dashboard/inventory/)."""

from __future__ import annotations

from django.urls import path

from plugins.installed.inventory import dashboard, quick_stock

app_name = 'inventory_dashboard'

urlpatterns = [
    path('warehouses/', dashboard.warehouses, name='warehouses'),
    path('quick/<uuid:product_id>/', quick_stock.quick_stock, name='quick_stock'),
]
