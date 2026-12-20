from django.urls import path

from plugins.installed.quote_requests import views

app_name = 'quote_requests'

urlpatterns = [
    path('', views.submit, name='submit'),
    path('sent/', views.sent, name='sent'),
]
