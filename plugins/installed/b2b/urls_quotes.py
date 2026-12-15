"""The customer's page of one quote (``/quotes/<token>/``)."""

from __future__ import annotations

from django.urls import path

from plugins.installed.b2b import views_quote

app_name = 'b2b_quotes'

urlpatterns = [path('<str:token>/', views_quote.quote, name='quote')]
