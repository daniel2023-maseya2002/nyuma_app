"""
URL routing for commissions.

Uses SimpleRouter — consistent with transactions/urls.py, avoids the
DefaultRouter api-root stacking bug.
"""

from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .views import CommissionAdminViewSet, CommissionOwnerViewSet

router = SimpleRouter()
router.register(r'my', CommissionOwnerViewSet, basename='owner-commission')
router.register(r'admin', CommissionAdminViewSet, basename='admin-commission')

urlpatterns = [
    path('', include(router.urls)),
]