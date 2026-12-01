"""
URL routing for the transactions app.

Uses SimpleRouter (not DefaultRouter) to avoid the api-root
stacking bug from properties/urls.py.
"""

from django.urls import include, path
from rest_framework.routers import SimpleRouter

from .views import TransactionAdminViewSet, TransactionOwnerViewSet

router = SimpleRouter()
router.register(r'my', TransactionOwnerViewSet, basename='owner-transaction')
router.register(r'admin', TransactionAdminViewSet, basename='admin-transaction')

urlpatterns = [
    path('', include(router.urls)),
]