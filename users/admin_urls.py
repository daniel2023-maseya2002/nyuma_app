"""URLs for admin user management. Mounted at /api/users/admin/."""

from django.urls import path

from .admin_views import (
    AdminOwnerApproveView,
    AdminOwnerListView,
    AdminOwnerReactivateView,
    AdminOwnerRejectView,
    AdminOwnerSuspendView,
)

app_name = 'users-admin'

urlpatterns = [
    path('', AdminOwnerListView.as_view(), name='owner-list'),
    path('<int:pk>/approve/', AdminOwnerApproveView.as_view(), name='owner-approve'),
    path('<int:pk>/reject/', AdminOwnerRejectView.as_view(), name='owner-reject'),
    path('<int:pk>/suspend/', AdminOwnerSuspendView.as_view(), name='owner-suspend'),
    path('<int:pk>/reactivate/', AdminOwnerReactivateView.as_view(), name='owner-reactivate'),
]
