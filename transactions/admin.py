"""Django admin for transactions."""

from django.contrib import admin

from .models import RentalTerms, SaleTerms, Transaction


class RentalTermsInline(admin.StackedInline):
    model = RentalTerms
    extra = 0
    can_delete = False


class SaleTermsInline(admin.StackedInline):
    model = SaleTerms
    extra = 0
    can_delete = False


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'transaction_type', 'status',
        'property_obj', 'client_name', 'client_phone',
        'created_at', 'confirmed_at', 'completed_at',
    )
    list_filter = ('status', 'transaction_type', 'created_at')
    search_fields = (
        'reference', 'client_name', 'client_phone',
        'property_obj__reference', 'property_obj__title',
    )
    readonly_fields = (
        'reference', 'owner',
        'commission_snapshot', 'commission_record',
        'created_at', 'confirmed_at', 'completed_at', 'cancelled_at',
        'updated_at',
    )
    raw_id_fields = ('property_obj',)
    inlines = [RentalTermsInline, SaleTermsInline]

    fieldsets = (
        (None, {
            'fields': ('reference', 'property_obj', 'owner', 'transaction_type', 'status'),
        }),
        ('Client', {
            'fields': ('client_name', 'client_phone', 'client_email'),
        }),
        ('Lifecycle', {
            'fields': (
                'created_at', 'confirmed_at', 'completed_at',
                'cancelled_at', 'updated_at',
            ),
        }),
        ('Commission', {
            'fields': ('commission_snapshot', 'commission_record'),
        }),
        ('Notes', {
            'fields': ('notes', 'cancellation_reason'),
        }),
    )


@admin.register(RentalTerms)
class RentalTermsAdmin(admin.ModelAdmin):
    list_display = (
        'transaction', 'guarantee_months', 'standard_guarantee_amount',
        'nyuma_participates', 'reduced_guarantee_amount',
    )
    search_fields = ('transaction__reference',)
    raw_id_fields = ('transaction',)


@admin.register(SaleTerms)
class SaleTermsAdmin(admin.ModelAdmin):
    list_display = ('transaction', 'sale_price', 'deposit_amount')
    search_fields = ('transaction__reference',)
    raw_id_fields = ('transaction',)