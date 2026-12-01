"""
URL routes for the users app.

Split into auth routes (mounted at /api/auth/) and user routes (at /api/users/).
"""

from django.urls import path

from .views import (
    LoginView,
    LogoutView,
    MeView,
    PasswordChangeView,
    RefreshView,
    RegisterOwnerView,
    UserDetailView,
    UserListView,
)

app_name = 'users'

# Mounted at /api/auth/
auth_urlpatterns = [
    path('register/', RegisterOwnerView.as_view(), name='register'),
    path('login/', LoginView.as_view(), name='login'),
    path('refresh/', RefreshView.as_view(), name='refresh'),
    path('logout/', LogoutView.as_view(), name='logout'),
]

# Mounted at /api/users/
user_urlpatterns = [
    path('', UserListView.as_view(), name='user-list'),
    path('me/', MeView.as_view(), name='user-me'),
    path('me/password/', PasswordChangeView.as_view(), name='user-password-change'),
    path('<int:pk>/', UserDetailView.as_view(), name='user-detail'),
]