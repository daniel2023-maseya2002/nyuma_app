"""
Auth and user profile endpoints for Nyuma.

Routes (mounted at /api/auth/ and /api/users/):
    POST /api/auth/register/         - owner self-registration
    POST /api/auth/login/            - obtain JWT (access + refresh)
    POST /api/auth/refresh/          - refresh access token (rotates refresh)
    POST /api/auth/logout/           - blacklist refresh token
    GET  /api/users/me/              - current user
    PATCH /api/users/me/             - update own profile
    POST /api/users/me/password/     - change password
    GET  /api/users/                 - admin: list users
    GET  /api/users/{id}/            - admin or self: user detail

IMPORTANT: Do NOT evaluate `User.objects...` at module import time
(no `queryset = ...` class attributes referencing the user model).
That would trigger a chicken-and-egg error during `makemigrations`
when the active user model is still Django's default. Always use
`get_queryset()` so the query is built lazily, at request time.
"""

from django.contrib.auth import get_user_model
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView

from .permissions import IsAdminRole, IsSelfOrAdmin
from .serializers import (
    LoginSerializer,
    OwnerRegistrationSerializer,
    PasswordChangeSerializer,
    ProfileUpdateSerializer,
    UserSerializer,
)

User = get_user_model()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

class RegisterOwnerView(generics.CreateAPIView):
    """POST /api/auth/register/ — public owner signup (PENDING approval)."""
    serializer_class = OwnerRegistrationSerializer
    permission_classes = [permissions.AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                'detail': (
                    'Registration successful. '
                    'Your account is pending administrator approval.'
                ),
                'user': UserSerializer(user).data,
            },
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    """POST /api/auth/login/ — returns access + refresh tokens + user info."""
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = LoginSerializer(
            data=request.data, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class RefreshView(TokenRefreshView):
    """POST /api/auth/refresh/ — rotate refresh token."""
    permission_classes = [permissions.AllowAny]


class LogoutView(APIView):
    """POST /api/auth/logout/ — blacklist the provided refresh token."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        refresh = request.data.get('refresh')
        if not refresh:
            return Response(
                {'detail': 'refresh token is required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            token = RefreshToken(refresh)
            token.blacklist()
        except Exception:
            return Response(
                {'detail': 'Invalid or already blacklisted refresh token.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# User profile
# ---------------------------------------------------------------------------

class MeView(generics.RetrieveUpdateAPIView):
    """
    GET   /api/users/me/  - current user
    PATCH /api/users/me/  - update own profile fields
    """
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user

    def get_serializer_class(self):
        if self.request.method in ('PATCH', 'PUT'):
            return ProfileUpdateSerializer
        return UserSerializer


class PasswordChangeView(APIView):
    """POST /api/users/me/password/ — change password (requires current)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        serializer = PasswordChangeSerializer(
            data=request.data, context={'request': request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(
            {'detail': 'Password changed successfully.'},
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# Admin user management (scaffolding for Step 9)
# ---------------------------------------------------------------------------

class UserListView(generics.ListAPIView):
    """GET /api/users/ — admin only."""
    serializer_class = UserSerializer
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        return User.objects.all().order_by('-created_at')


class UserDetailView(generics.RetrieveAPIView):
    """GET /api/users/{id}/ — admin can view any, a user can view themselves."""
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated, IsSelfOrAdmin]

    def get_queryset(self):
        return User.objects.all()