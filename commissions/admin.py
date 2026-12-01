"""Django admin for commissions."""

from django.contrib import admin

from .models import Commission


@admin.register(Commission)
class CommissionAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'transaction', 'owner', 'status',
        'owner_incentive_amount', 'nyuma_revenue_amount',
        'client_savings_amount', 'currency',
        'due_date', 'paid_at',
    )
    list_filter = ('status', 'currency', 'created_at', 'due_date')
    search_fields = (
        'transaction__reference',
        'transaction__property_obj__reference',
        'owner__email',
        'payment_reference',
    )
    readonly_fields = (
        'transaction', 'snapshot', 'owner',
        'owner_incentive_amount', 'nyuma_revenue_amount',
        'client_savings_amount', 'currency',
        'status', 'due_date', 'paid_at',
        'payment_reference', 'payment_method', 'payment_notes',
        'cancelled_at', 'cancellation_reason',
        'created_at', 'updated_at',
    )

    def has_add_permission(self, request):
        # Commissions are created programmatically at transaction completion
        return False

    def has_delete_permission(self, request, obj=None):
        return False