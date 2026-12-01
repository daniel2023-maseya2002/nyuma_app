"""
Serializers for the transactions app.
"""

from rest_framework import serializers

from .models import RentalTerms, SaleTerms, Transaction


class RentalTermsSerializer(serializers.ModelSerializer):
    class Meta:
        model = RentalTerms
        fields = [
            'guarantee_months', 'standard_guarantee_amount',
            'nyuma_participates', 'reduced_guarantee_amount',
            'first_month_rent_required', 'other_fees',
        ]

    def validate(self, attrs):
        participates = attrs.get('nyuma_participates', False)
        reduced = attrs.get('reduced_guarantee_amount')
        standard = attrs.get('standard_guarantee_amount')
        if participates and reduced is None:
            raise serializers.ValidationError({
                'reduced_guarantee_amount':
                    'Required when nyuma_participates=True.'
            })
        if not participates and reduced is not None:
            raise serializers.ValidationError({
                'reduced_guarantee_amount':
                    'Must be empty when nyuma_participates=False.'
            })
        if reduced is not None and standard is not None and reduced >= standard:
            raise serializers.ValidationError({
                'reduced_guarantee_amount':
                    'Must be strictly lower than standard_guarantee_amount.'
            })
        return attrs


class SaleTermsSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleTerms
        fields = ['sale_price', 'deposit_amount', 'other_fees', 'notes']


class CommissionSnapshotBriefSerializer(serializers.Serializer):
    reference_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    client_savings_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    owner_incentive_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    nyuma_revenue_amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    created_at = serializers.DateTimeField()


class TransactionListSerializer(serializers.ModelSerializer):
    """Lightweight -- for owner dashboard list."""

    property_reference = serializers.CharField(
        source='property_obj.reference', read_only=True,
    )
    property_title = serializers.CharField(
        source='property_obj.title', read_only=True,
    )

    class Meta:
        model = Transaction
        fields = [
            'id', 'reference', 'transaction_type', 'status',
            'property_obj', 'property_reference', 'property_title',
            'client_name', 'client_phone',
            'created_at', 'confirmed_at', 'completed_at',
        ]
        read_only_fields = fields


class TransactionDetailSerializer(serializers.ModelSerializer):
    """Full representation including nested terms and commission snapshot."""

    property_reference = serializers.CharField(
        source='property_obj.reference', read_only=True,
    )
    property_title = serializers.CharField(
        source='property_obj.title', read_only=True,
    )
    owner_email = serializers.EmailField(source='owner.email', read_only=True)
    rental_terms = RentalTermsSerializer(read_only=True)
    sale_terms = SaleTermsSerializer(read_only=True)
    commission_snapshot = CommissionSnapshotBriefSerializer(read_only=True)

    class Meta:
        model = Transaction
        fields = [
            'id', 'reference', 'transaction_type', 'status',
            'property_obj', 'property_reference', 'property_title',
            'owner', 'owner_email',
            'client_name', 'client_phone', 'client_email',
            'rental_terms', 'sale_terms',
            'commission_snapshot',
            'commission_record',
            'notes', 'cancellation_reason',
            'created_at', 'confirmed_at', 'completed_at', 'cancelled_at',
            'updated_at',
        ]
        read_only_fields = fields


class TransactionCreateSerializer(serializers.ModelSerializer):
    """
    Owner creates a PENDING transaction. Nested terms are created atomically.
    Only one of rental_terms / sale_terms may be provided, matching
    transaction_type.
    """

    rental_terms = RentalTermsSerializer(required=False)
    sale_terms = SaleTermsSerializer(required=False)

    class Meta:
        model = Transaction
        fields = [
            'id', 'reference', 'transaction_type',
            'property_obj',
            'client_name', 'client_phone', 'client_email',
            'rental_terms', 'sale_terms',
            'notes',
        ]
        read_only_fields = ['id', 'reference']

    def validate(self, attrs):
        transaction_type = attrs.get('transaction_type')
        property_obj = attrs.get('property_obj')
        rental_terms = attrs.get('rental_terms')
        sale_terms = attrs.get('sale_terms')

        if transaction_type == Transaction.TransactionType.RENT:
            if rental_terms is None:
                raise serializers.ValidationError({
                    'rental_terms': 'Required for RENT transactions.'
                })
            if sale_terms is not None:
                raise serializers.ValidationError({
                    'sale_terms': 'Not allowed for RENT transactions.'
                })
        elif transaction_type == Transaction.TransactionType.SALE:
            if sale_terms is None:
                raise serializers.ValidationError({
                    'sale_terms': 'Required for SALE transactions.'
                })
            if rental_terms is not None:
                raise serializers.ValidationError({
                    'rental_terms': 'Not allowed for SALE transactions.'
                })

        if property_obj is not None:
            if not property_obj.is_publicly_visible:
                raise serializers.ValidationError({
                    'property_obj':
                        'Property must be approved, active, and available to transact.'
                })

            if property_obj.transaction_type != transaction_type:
                raise serializers.ValidationError({
                    'transaction_type':
                        f'Property is listed for {property_obj.transaction_type}, '
                        f'not {transaction_type}.'
                })

            conflicting = Transaction.objects.filter(
                property_obj=property_obj,
                status__in=[Transaction.Status.CONFIRMED, Transaction.Status.COMPLETED],
            )
            if conflicting.exists():
                raise serializers.ValidationError({
                    'property_obj':
                        'This property already has an active or completed transaction.'
                })

        return attrs

    def create(self, validated_data):
        rental_data = validated_data.pop('rental_terms', None)
        sale_data = validated_data.pop('sale_terms', None)

        property_obj = validated_data['property_obj']

        transaction = Transaction.objects.create(
            owner=property_obj.owner,
            **validated_data,
        )

        if rental_data is not None:
            terms = RentalTerms.objects.create(transaction=transaction, **rental_data)
            terms.clean()
        if sale_data is not None:
            SaleTerms.objects.create(transaction=transaction, **sale_data)

        return transaction


class CancelTransactionSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)