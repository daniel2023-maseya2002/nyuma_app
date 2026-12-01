"""Serializers for the admin user-management endpoints."""

from rest_framework import serializers

from .models import User


class AdminUserListSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id', 'email', 'role', 'approval_status',
            'is_suspended', 'is_active',
            'phone', 'whatsapp_number',
            'created_at', 'approved_at', 'suspended_at',
        ]
        read_only_fields = fields


class ApproveOwnerSerializer(serializers.Serializer):
    pass


class RejectOwnerSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class SuspendOwnerSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)
