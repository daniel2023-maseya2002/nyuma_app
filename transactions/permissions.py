"""
Object-level permissions for transactions.

Reuses the same patterns as properties:
  - Owner may act on their own transactions only
  - Admin may act on any
"""

from rest_framework.permissions import BasePermission


class IsTransactionOwnerOrAdmin(BasePermission):
    """The transaction's owner (via `owner` FK) or an admin."""
    message = 'You do not have permission to act on this transaction.'

    def has_object_permission(self, request, view, obj):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if getattr(user, 'role', None) == 'ADMIN':
            return True
        return obj.owner_id == user.id