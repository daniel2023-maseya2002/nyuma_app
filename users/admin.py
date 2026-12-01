"""
Django admin registration for the custom User model.

The Django admin is used for internal operations; our production admin
dashboard (React, later) will consume the DRF API.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ['-created_at']
    list_display = (
        'email', 'username', 'role', 'approval_status',
        'is_suspended', 'is_active', 'created_at',
    )
    list_filter = (
        'role', 'approval_status', 'is_suspended', 'is_active', 'preferred_language',
    )
    search_fields = ('email', 'username', 'phone', 'whatsapp_number')

    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal info', {
            'fields': ('username', 'first_name', 'last_name', 'phone',
                       'whatsapp_number', 'preferred_language', 'bio',
                       'profile_picture'),
        }),
        ('Role & lifecycle', {
            'fields': ('role', 'approval_status', 'approved_at',
                       'is_suspended', 'suspension_reason', 'suspended_at'),
        }),
        ('Permissions', {
            'fields': ('is_active', 'is_staff', 'is_superuser',
                       'groups', 'user_permissions'),
        }),
        ('Dates', {'fields': ('last_login', 'date_joined', 'created_at', 'updated_at')}),
    )
    readonly_fields = ('created_at', 'updated_at', 'approved_at', 'suspended_at')

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'username', 'password1', 'password2',
                       'role', 'approval_status'),
        }),
    )