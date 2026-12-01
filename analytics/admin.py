"""Django admin for analytics — read-only inspection."""

from django.contrib import admin

from .models import ViewModel, WhatsAppClick


@admin.register(ViewModel)
class ViewModelAdmin(admin.ModelAdmin):
    list_display = ('property', 'viewer', 'ip_address', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('property__reference', 'property__title', 'ip_address', 'viewer__email')
    date_hierarchy = 'created_at'
    readonly_fields = (
        'property', 'ip_address', 'user_agent', 'viewer', 'created_at',
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(WhatsAppClick)
class WhatsAppClickAdmin(admin.ModelAdmin):
    list_display = ('property', 'ip_address', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('property__reference', 'property__title', 'ip_address')
    date_hierarchy = 'created_at'
    readonly_fields = ('property', 'ip_address', 'user_agent', 'created_at')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False