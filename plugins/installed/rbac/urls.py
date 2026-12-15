from django.urls import path

from plugins.installed.rbac import dashboard

app_name = 'rbac'

urlpatterns = [
    path('people/<uuid:user_id>/grant/', dashboard.role_grant, name='grant'),
    path('bindings/<uuid:binding_id>/revoke/', dashboard.role_revoke, name='revoke'),
    path('roles/new/', dashboard.role_edit, name='role_new'),
    path('roles/<uuid:role_id>/', dashboard.role_edit, name='role_edit'),
    path('roles/<uuid:role_id>/delete/', dashboard.role_delete, name='role_delete'),
    path('enforcement/', dashboard.enforcement_set, name='enforcement'),
]
