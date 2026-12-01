"""
DRF permission classes for Nyuma.

All business-rule checks happen here — never in views, never in serializers
that could be bypassed. Views just declare `permission_classes = [...]`.
"""

from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsAdminRole(BasePermission):
    """Admin role only. Use for platform management endpoints."""
    message = 'Administrator privileges are required.'

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and getattr(user, 'role', None) == 'ADMIN'
            and user.is_active
        )


class IsApprovedOwner(BasePermission):
    """
    Owner role, approved, not suspended.
    Use for owner-only write endpoints (create/edit property, view stats, etc).
    """
    message = 'An approved, non-suspended owner account is required.'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        return bool(getattr(user, 'can_manage_properties', False))


class IsOwnerOrAdminReadOnly(BasePermission):
    """
    Anyone (including anonymous) can read.
    Only approved owners or admins can write.
    """
    message = 'Write access requires an approved owner or admin account.'

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, 'role', None) == 'ADMIN':
            return user.is_active
        return bool(getattr(user, 'can_manage_properties', False))


class IsSelfOrAdmin(BasePermission):
    """
    Object-level: the user can access their own record, or an admin can access any.
    For endpoints like /api/users/{id}/.
    """
    message = 'You can only access your own account.'

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, 'role', None) == 'ADMIN':
            return True
        return obj == user