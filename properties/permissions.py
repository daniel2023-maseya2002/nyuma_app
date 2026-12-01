"""
Object-level permissions for the properties app.

The public list/detail endpoint uses AllowAny (with queryset filtering for
visibility). The owner endpoints require authentication + ownership.
The admin endpoints require the admin role.
"""

from rest_framework.permissions import BasePermission, SAFE_METHODS


class IsPropertyOwnerOrAdmin(BasePermission):
    """
    Object-level: only the property's owner or an admin can modify.
    Read access is allowed to any authenticated user for safety
    (public listing access is handled by the public endpoint).
    """
    message = 'You do not have permission to modify this property.'

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, 'role', None) == 'ADMIN':
            return True
        return obj.owner_id == user.id


class IsOwnerOfProperty(BasePermission):
    """
    Stricter: only the owner (not admins). Used for endpoints like
    'mark as rented' where admin intervention is not desired.
    """
    message = 'Only the property owner can perform this action.'

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        return obj.owner_id == user.id