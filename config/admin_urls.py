"""URLs for platform-level admin endpoints. Mounted at /api/admin/."""

from django.urls import path

from .admin_views import AdminDashboardView

app_name = 'platform-admin'

urlpatterns = [
    path('dashboard/', AdminDashboardView.as_view(), name='dashboard'),
]
