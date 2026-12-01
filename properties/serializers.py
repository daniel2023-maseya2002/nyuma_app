"""
Serializers for the Nyuma properties app.

Split by purpose:
    - CategorySerializer, AmenitySerializer, LocationSerializer   (reference data)
    - PropertyImageSerializer                                     (read images)
    - PropertyListSerializer                                      (public + owner list)
    - PropertyDetailSerializer                                    (public + owner detail)
    - PropertyCreateUpdateSerializer                              (owner create/update)
    - StatusTransitionSerializer                                  (admin actions with reason)
    - PropertyCardSerializer                                      (Step 10 — landing card)
    - FacetBucketSerializer, FacetCountsSerializer                (Step 10 — facets)
"""

from decimal import Decimal

from rest_framework import serializers

from .models import Amenity, Category, Location, Property, PropertyImage


# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------

class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'slug', 'name', 'description', 'display_order']


class AmenitySerializer(serializers.ModelSerializer):
    class Meta:
        model = Amenity
        fields = ['id', 'slug', 'name', 'icon', 'display_order']


class LocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Location
        fields = [
            'id', 'country', 'city', 'neighborhood',
            'address_description',
            'latitude', 'longitude', 'is_approximate',
        ]


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

class PropertyImageSerializer(serializers.ModelSerializer):
    """Read-only representation of an uploaded image."""

    image_url = serializers.SerializerMethodField()

    class Meta:
        model = PropertyImage
        fields = ['id', 'image', 'image_url', 'caption', 'is_cover',
                  'display_order', 'uploaded_at']
        read_only_fields = ['id', 'image_url', 'uploaded_at']

    def get_image_url(self, obj):
        request = self.context.get('request')
        if not obj.image:
            return None
        url = obj.image.url
        return request.build_absolute_uri(url) if request else url


class PropertyImageUploadSerializer(serializers.ModelSerializer):
    """Multipart upload endpoint for one image at a time."""

    class Meta:
        model = PropertyImage
        fields = ['image', 'caption', 'is_cover', 'display_order']


# ---------------------------------------------------------------------------
# Property — list
# ---------------------------------------------------------------------------

class PropertyListSerializer(serializers.ModelSerializer):
    """Lightweight representation for lists (public search + owner dashboard)."""

    category = serializers.CharField(source='category.name', read_only=True)
    category_slug = serializers.CharField(source='category.slug', read_only=True)
    city = serializers.CharField(source='location.city', read_only=True)
    neighborhood = serializers.CharField(source='location.neighborhood', read_only=True)
    cover_image_url = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = [
            'id', 'reference', 'title',
            'category', 'category_slug',
            'transaction_type',
            'price', 'currency',
            'bedrooms', 'bathrooms', 'surface_area',
            'city', 'neighborhood',
            'approval_status', 'availability_status', 'visibility_status',
            'is_publicly_visible',
            'cover_image_url',
            'published_at', 'created_at',
        ]

    def get_cover_image_url(self, obj):
        request = self.context.get('request')
        img = obj.images.filter(is_cover=True).first()
        if not img:
            img = obj.images.first()
        if not img or not img.image:
            return None
        url = img.image.url
        return request.build_absolute_uri(url) if request else url


# ---------------------------------------------------------------------------
# Property — detail (with Step 5 cost breakdown)
# ---------------------------------------------------------------------------

class PropertyDetailSerializer(serializers.ModelSerializer):
    """
    Full representation for the detail page and owner editing.

    Includes computed cost breakdowns for rental properties (per Step 5):
      - standard_cost_breakdown
      - nyuma_cost_breakdown   (only if nyuma_participates)
      - commission_split       (only if nyuma_participates)
      - client_total_savings   (only if nyuma_participates)

    Sale properties return None for all four.
    """

    category = CategorySerializer(read_only=True)
    location = LocationSerializer(read_only=True)
    amenities = AmenitySerializer(many=True, read_only=True)
    images = PropertyImageSerializer(many=True, read_only=True)
    owner_email = serializers.EmailField(source='owner.email', read_only=True)
    effective_whatsapp_number = serializers.CharField(read_only=True)

    standard_cost_breakdown = serializers.SerializerMethodField()
    nyuma_cost_breakdown = serializers.SerializerMethodField()
    commission_split = serializers.SerializerMethodField()
    client_total_savings = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = [
            'id', 'reference', 'title', 'description',
            'owner', 'owner_email',
            'category', 'transaction_type',
            'price', 'currency',
            'bedrooms', 'bathrooms', 'surface_area',
            'has_parking', 'has_water', 'has_electricity', 'is_furnished',
            'amenities',
            'location',
            'owner_whatsapp_override',
            'effective_whatsapp_number',

            # Rental guarantee fields
            'standard_guarantee_months', 'standard_guarantee_amount',
            'nyuma_participates', 'nyuma_reduced_guarantee_amount',
            'first_month_rent_required', 'other_mandatory_fees',

            # Step 5 — computed cost breakdown
            'standard_cost_breakdown', 'nyuma_cost_breakdown',
            'commission_split', 'client_total_savings',

            # Three independent statuses
            'approval_status', 'approved_at', 'rejection_reason',
            'availability_status', 'rented_or_sold_at',
            'visibility_status', 'suspended_at', 'suspension_reason',

            # Counters
            'view_count', 'whatsapp_click_count',

            'images',
            'is_publicly_visible',
            'published_at',
            'created_at', 'updated_at',
        ]
        read_only_fields = fields

    def _calculate(self, obj):
        if obj.transaction_type != Property.TransactionType.RENT:
            return None

        from .commission_config import CommissionConfig
        from .rental_calculations import calculate_full_breakdown

        config = CommissionConfig.load()

        guarantee_months = (
            obj.standard_guarantee_months
            if obj.standard_guarantee_months is not None
            else config.default_guarantee_months
        )

        return calculate_full_breakdown(
            monthly_rent=obj.price,
            currency=obj.currency,
            guarantee_months=guarantee_months,
            standard_guarantee_amount=obj.standard_guarantee_amount,
            reduced_guarantee_amount=obj.nyuma_reduced_guarantee_amount,
            nyuma_participates=obj.nyuma_participates,
            first_month_rent_required=obj.first_month_rent_required,
            other_fees=obj.other_mandatory_fees,
            reference_months=config.commission_reference_months,
            client_savings_pct=config.client_savings_pct,
            owner_incentive_pct=config.owner_incentive_pct,
            nyuma_revenue_pct=config.nyuma_revenue_pct,
        )

    def get_standard_cost_breakdown(self, obj):
        calc = self._calculate(obj)
        if calc is None:
            return None
        return {
            'guarantee_amount': str(calc.standard.guarantee_amount),
            'commission_amount': str(calc.standard.commission_amount),
            'first_month_rent': str(calc.standard.first_month_rent),
            'other_fees': str(calc.standard.other_fees),
            'total_upfront': str(calc.standard.total_upfront),
            'currency': calc.standard.currency,
        }

    def get_nyuma_cost_breakdown(self, obj):
        calc = self._calculate(obj)
        if calc is None or not obj.nyuma_participates:
            return None
        return {
            'guarantee_amount': str(calc.nyuma.guarantee_amount),
            'commission_amount': str(calc.nyuma.commission_amount),
            'first_month_rent': str(calc.nyuma.first_month_rent),
            'other_fees': str(calc.nyuma.other_fees),
            'total_upfront': str(calc.nyuma.total_upfront),
            'currency': calc.nyuma.currency,
        }

    def get_commission_split(self, obj):
        calc = self._calculate(obj)
        if calc is None or not obj.nyuma_participates:
            return None
        split = calc.commission_split
        return {
            'reference_months': split.reference_months,
            'reference_amount': str(split.reference_amount),
            'client_savings_pct': str(split.client_savings_pct),
            'owner_incentive_pct': str(split.owner_incentive_pct),
            'nyuma_revenue_pct': str(split.nyuma_revenue_pct),
            'client_savings_amount': str(split.client_savings_amount),
            'owner_incentive_amount': str(split.owner_incentive_amount),
            'nyuma_revenue_amount': str(split.nyuma_revenue_amount),
        }

    def get_client_total_savings(self, obj):
        calc = self._calculate(obj)
        if calc is None or not obj.nyuma_participates:
            return None
        return str(calc.client_total_savings)


# ---------------------------------------------------------------------------
# Property — create/update (with Step 5 validation)
# ---------------------------------------------------------------------------

class PropertyCreateUpdateSerializer(serializers.ModelSerializer):
    """
    Used for owner create/update. Accepts nested location and amenity IDs.
    """

    location = LocationSerializer()
    amenity_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Amenity.objects.filter(is_active=True),
        required=False,
        write_only=True,
    )

    class Meta:
        model = Property
        fields = [
            'id', 'reference', 'title', 'description',
            'category', 'transaction_type',
            'price', 'currency',
            'bedrooms', 'bathrooms', 'surface_area',
            'has_parking', 'has_water', 'has_electricity', 'is_furnished',
            'amenity_ids',
            'location',
            'owner_whatsapp_override',

            # Rental guarantee fields — writable
            'standard_guarantee_months', 'standard_guarantee_amount',
            'nyuma_participates', 'nyuma_reduced_guarantee_amount',
            'first_month_rent_required', 'other_mandatory_fees',
        ]
        read_only_fields = ['id', 'reference']

    def validate(self, attrs):
        def get_field(name, default=None):
            if name in attrs:
                return attrs[name]
            if self.instance is not None:
                return getattr(self.instance, name, default)
            return default

        transaction_type = get_field('transaction_type', Property.TransactionType.RENT)
        price = get_field('price')
        participates = get_field('nyuma_participates', False)
        reduced = get_field('nyuma_reduced_guarantee_amount')
        standard_amount = get_field('standard_guarantee_amount')
        standard_months = get_field('standard_guarantee_months')

        errors = {}

        if participates and reduced is None:
            errors['nyuma_reduced_guarantee_amount'] = (
                'Required when nyuma_participates is True.'
            )

        if not participates and reduced is not None:
            errors['nyuma_reduced_guarantee_amount'] = (
                'Must be empty when nyuma_participates is False.'
            )

        if (
            reduced is not None
            and standard_amount is not None
            and Decimal(reduced) >= Decimal(standard_amount)
        ):
            errors['nyuma_reduced_guarantee_amount'] = (
                f'Reduced guarantee ({reduced}) must be lower than '
                f'standard guarantee ({standard_amount}).'
            )

        if transaction_type == Property.TransactionType.RENT:
            if (
                price is not None
                and standard_months is not None
                and standard_amount is not None
            ):
                try:
                    computed = Decimal(price) * Decimal(standard_months)
                    if Decimal(standard_amount) < computed:
                        errors['standard_guarantee_amount'] = (
                            f'Standard guarantee amount ({standard_amount}) is '
                            f'less than rent ({price}) × months ({standard_months}) '
                            f'= {computed}. Correct the amount or months.'
                        )
                except (ValueError, ArithmeticError):
                    pass

        if errors:
            raise serializers.ValidationError(errors)

        return attrs

    def create(self, validated_data):
        location_data = validated_data.pop('location')
        amenity_ids = validated_data.pop('amenity_ids', [])
        location = Location.objects.create(**location_data)
        property_obj = Property.objects.create(location=location, **validated_data)
        if amenity_ids:
            property_obj.amenities.set(amenity_ids)
        return property_obj

    def update(self, instance, validated_data):
        location_data = validated_data.pop('location', None)
        amenity_ids = validated_data.pop('amenity_ids', None)

        if location_data is not None:
            for field, value in location_data.items():
                setattr(instance.location, field, value)
            instance.location.save()

        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()

        if amenity_ids is not None:
            instance.amenities.set(amenity_ids)

        return instance


# ---------------------------------------------------------------------------
# Status actions
# ---------------------------------------------------------------------------

class StatusTransitionSerializer(serializers.Serializer):
    """For admin endpoints that need a reason (reject/suspend)."""
    reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)


# ---------------------------------------------------------------------------
# Step 10 — Landing, facets, cards
# ---------------------------------------------------------------------------

class PropertyCardSerializer(serializers.ModelSerializer):
    """
    Ultra-light card for landing rows and search result tiles.
    Just what a card shows — image, title, price, location, type.
    """

    category = serializers.CharField(source='category.name', read_only=True)
    category_slug = serializers.CharField(source='category.slug', read_only=True)
    city = serializers.CharField(source='location.city', read_only=True)
    neighborhood = serializers.CharField(source='location.neighborhood', read_only=True)
    cover_image_url = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = [
            'id', 'reference', 'title',
            'category', 'category_slug',
            'transaction_type',
            'price', 'currency',
            'bedrooms', 'bathrooms', 'surface_area',
            'city', 'neighborhood',
            'cover_image_url',
            'published_at',
        ]

    def get_cover_image_url(self, obj):
        request = self.context.get('request')
        img = obj.images.filter(is_cover=True).first() or obj.images.first()
        if not img or not img.image:
            return None
        url = img.image.url
        return request.build_absolute_uri(url) if request else url


class FacetBucketSerializer(serializers.Serializer):
    value = serializers.CharField()
    label = serializers.CharField()
    count = serializers.IntegerField()


class FacetCountsSerializer(serializers.Serializer):
    """
    Documentation-only serializer describing the shape returned by
    FacetCountsView. Used by drf-spectacular for schema generation.
    """
    transaction_type = FacetBucketSerializer(many=True)
    category = FacetBucketSerializer(many=True)
    city = FacetBucketSerializer(many=True)
    price_buckets = FacetBucketSerializer(many=True)