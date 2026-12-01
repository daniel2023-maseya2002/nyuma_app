"""
Django admin for properties.

Used by internal staff before the React admin dashboard (Step 9) is built.
"""

from django.contrib import admin

from .commission_config import CommissionConfig
from .commission_snapshot import CommissionSnapshot
from .models import Amenity, Category, Location, Property, PropertyImage


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'display_order', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'slug')
    ordering = ('display_order', 'name')


@admin.register(Amenity)
class AmenityAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'display_order', 'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ('country', 'city', 'neighborhood', 'is_approximate')
    list_filter = ('country', 'is_approximate')
    search_fields = ('country', 'city', 'neighborhood')


class PropertyImageInline(admin.TabularInline):
    model = PropertyImage
    extra = 1
    fields = ('image', 'caption', 'is_cover', 'display_order')


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = (
        'reference', 'title', 'owner', 'category', 'transaction_type',
        'price', 'currency', 'approval_status', 'availability_status',
        'visibility_status', 'published_at',
    )
    list_filter = (
        'approval_status', 'availability_status', 'visibility_status',
        'transaction_type', 'category', 'currency',
    )
    search_fields = ('reference', 'title', 'owner__email', 'location__city')
    readonly_fields = (
        'reference', 'view_count', 'whatsapp_click_count',
        'published_at', 'approved_at', 'suspended_at', 'rented_or_sold_at',
        'created_at', 'updated_at',
    )
    raw_id_fields = ('owner', 'location')
    filter_horizontal = ('amenities',)
    inlines = [PropertyImageInline]

    fieldsets = (
        (None, {
            'fields': ('reference', 'owner', 'title', 'description',
                       'category', 'transaction_type'),
        }),
        ('Pricing', {
            'fields': ('price', 'currency'),
        }),
        ('Characteristics', {
            'fields': (
                'bedrooms', 'bathrooms', 'surface_area',
                'has_parking', 'has_water', 'has_electricity',
                'is_furnished', 'amenities',
            ),
        }),
        ('Location', {
            'fields': ('location', 'owner_whatsapp_override'),
        }),
        ('Rental guarantee', {
            'fields': (
                'standard_guarantee_months', 'standard_guarantee_amount',
                'nyuma_participates', 'nyuma_reduced_guarantee_amount',
                'first_month_rent_required', 'other_mandatory_fees',
            ),
        }),
        ('Approval', {
            'fields': ('approval_status', 'approved_at', 'rejection_reason'),
        }),
        ('Availability', {
            'fields': ('availability_status', 'rented_or_sold_at'),
        }),
        ('Visibility', {
            'fields': ('visibility_status', 'suspended_at', 'suspension_reason'),
        }),
        ('Counters', {
            'fields': ('view_count', 'whatsapp_click_count'),
        }),
        ('Timestamps', {
            'fields': ('published_at', 'created_at', 'updated_at'),
        }),
    )


@admin.register(PropertyImage)
class PropertyImageAdmin(admin.ModelAdmin):
    list_display = ('property', 'is_cover', 'display_order', 'uploaded_at')
    list_filter = ('is_cover',)
    search_fields = ('property__reference', 'property__title')


# ---------------------------------------------------------------------------
# Step 5 — Commission configuration and snapshots
# ---------------------------------------------------------------------------

@admin.register(CommissionConfig)
class CommissionConfigAdmin(admin.ModelAdmin):
    list_display = (
        'commission_reference_months',
        'client_savings_pct', 'owner_incentive_pct', 'nyuma_revenue_pct',
        'default_guarantee_months', 'updated_at',
    )
    readonly_fields = ('updated_at',)

    def has_add_permission(self, request):
        # Singleton — the row already exists; only edit is allowed
        return not CommissionConfig.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CommissionSnapshot)
class CommissionSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        'id', 'property', 'reference_amount',
        'client_savings_amount', 'owner_incentive_amount', 'nyuma_revenue_amount',
        'created_at',
    )
    list_filter = ('currency', 'created_at')
    search_fields = ('property__reference', 'property__title', 'notes')
    readonly_fields = (
        'property', 'monthly_rent', 'currency',
        'commission_reference_months', 'reference_amount',
        'client_savings_pct', 'owner_incentive_pct', 'nyuma_revenue_pct',
        'client_savings_amount', 'owner_incentive_amount', 'nyuma_revenue_amount',
        'created_at', 'notes',
    )

    def has_add_permission(self, request):
        # Snapshots are created programmatically (Step 6)
        return False

    def has_change_permission(self, request, obj=None):
        # Immutable
        return False