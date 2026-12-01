"""
Root URL configuration for the Nyuma backend.
"""

from django.contrib import admin
from django.http import JsonResponse
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

from users.urls import auth_urlpatterns, user_urlpatterns


def health(request):
    """Liveness probe for load balancers and Cloudflare health checks."""
    return JsonResponse({'status': 'ok', 'service': 'nyuma-backend'})


urlpatterns = [
    path('admin/', admin.site.urls),

    # Health check (unauthenticated, unthrottled — must return fast)
    path('health/', health, name='health'),

    # Auth (register, login, refresh, logout)
    path('api/auth/', include((auth_urlpatterns, 'auth'))),

    # User profile / admin user management
    path('api/users/', include((user_urlpatterns, 'users'))),

    # Properties (public, owner, admin)
    path('api/properties/', include('properties.urls')),

    # Transactions (owner create/view, admin moderation)
    path('api/transactions/', include('transactions.urls')),

    # Commissions (owner view-only, admin management)
    path('api/commissions/', include('commissions.urls')),

    # Analytics (owner and admin dashboards)
    path('api/analytics/', include('analytics.urls')),

    path('api/users/admin/', include(('users.admin_urls', 'users-admin'), namespace='users-admin')),
    path('api/admin/', include(('config.admin_urls', 'platform-admin'), namespace='platform-admin')),

    # API docs
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/swagger/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/docs/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]

# Serve media files during development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)