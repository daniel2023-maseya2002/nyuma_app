"""
Serializers for the commissions app.
"""

from rest_framework import serializers

from .models import Commission


class CommissionSnapshotBriefSerializer(serializers.Serializer):
    """Read-only brief of the frozen split this commission is based on."""
    reference_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    commission_reference_months = serializers.IntegerField()
    client_savings_pct = serializers.DecimalField(max_digits=5, decimal_places=2)
    owner_incentive_pct = serializers.DecimalField(max_digits=5, decimal_places=2)
    nyuma_revenue_pct = serializers.DecimalField(max_digits=5, decimal_places=2)


class CommissionListSerializer(serializers.ModelSerializer):
    """Lightweight list — for owner and admin dashboards."""

    transaction_reference = serializers.CharField(
        source='transaction.reference', read_only=True,
    )
    property_reference = serializers.CharField(
        source='transaction.property_obj.reference', read_only=True,
    )
    property_title = serializers.CharField(
        source='transaction.property_obj.title', read_only=True,
    )
    client_name = serializers.CharField(
        source='transaction.client_name', read_only=True,
    )

    class Meta:
        model = Commission
        fields = [
            'id', 'transaction', 'transaction_reference',
            'property_reference', 'property_title', 'client_name',
            'owner', 'status',
            'owner_incentive_amount', 'nyuma_revenue_amount',
            'client_savings_amount', 'currency',
            'due_date', 'paid_at',
            'created_at',
        ]
        read_only_fields = fields


class CommissionDetailSerializer(serializers.ModelSerializer):
    """Full detail — includes snapshot percentages, payment info, cancel reason."""

    transaction_reference = serializers.CharField(
        source='transaction.reference', read_only=True,
    )
    property_reference = serializers.CharField(
        source='transaction.property_obj.reference', read_only=True,
    )
    property_title = serializers.CharField(
        source='transaction.property_obj.title', read_only=True,
    )
    owner_email = serializers.EmailField(source='owner.email', read_only=True)
    snapshot = CommissionSnapshotBriefSerializer(read_only=True)
    total_reference_amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, read_only=True,
    )

    class Meta:
        model = Commission
        fields = [
            'id', 'transaction', 'transaction_reference',
            'property_reference', 'property_title',
            'owner', 'owner_email',
            'snapshot', 'total_reference_amount',
            'owner_incentive_amount', 'nyuma_revenue_amount',
            'client_savings_amount', 'currency',
            'status', 'due_date',
            'paid_at', 'payment_reference', 'payment_method', 'payment_notes',
            'cancelled_at', 'cancellation_reason',
            'created_at', 'updated_at',
        ]
        read_only_fields = fields


class MarkPaidSerializer(serializers.Serializer):
    payment_reference = serializers.CharField(
        max_length=120, required=False, allow_blank=True,
    )
    payment_method = serializers.CharField(
        max_length=64, required=False, allow_blank=True,
    )
    payment_notes = serializers.CharField(
        required=False, allow_blank=True, max_length=2000,
    )


class CancelCommissionSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)