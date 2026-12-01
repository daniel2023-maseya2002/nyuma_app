"""
Filters for the public property list endpoint.

All filters compose — e.g.
    /api/properties/?city=Goma&transaction_type=RENT&min_price=50&max_price=200
"""

import math

import django_filters

from .models import Amenity, Category, Property


class PropertyFilter(django_filters.FilterSet):
    # Category (slug-based, so filters stay stable even if admin renames labels)
    category = django_filters.CharFilter(field_name='category__slug', lookup_expr='iexact')
    category_id = django_filters.NumberFilter(field_name='category_id')

    transaction_type = django_filters.CharFilter(field_name='transaction_type', lookup_expr='iexact')
    currency = django_filters.CharFilter(field_name='currency', lookup_expr='iexact')

    # Location
    city = django_filters.CharFilter(field_name='location__city', lookup_expr='iexact')
    neighborhood = django_filters.CharFilter(field_name='location__neighborhood', lookup_expr='iexact')
    country = django_filters.CharFilter(field_name='location__country', lookup_expr='iexact')

    # Price range
    min_price = django_filters.NumberFilter(field_name='price', lookup_expr='gte')
    max_price = django_filters.NumberFilter(field_name='price', lookup_expr='lte')

    # Characteristics
    min_bedrooms = django_filters.NumberFilter(field_name='bedrooms', lookup_expr='gte')
    max_bedrooms = django_filters.NumberFilter(field_name='bedrooms', lookup_expr='lte')
    min_bathrooms = django_filters.NumberFilter(field_name='bathrooms', lookup_expr='gte')
    min_surface = django_filters.NumberFilter(field_name='surface_area', lookup_expr='gte')
    max_surface = django_filters.NumberFilter(field_name='surface_area', lookup_expr='lte')

    has_parking = django_filters.BooleanFilter(field_name='has_parking')
    has_water = django_filters.BooleanFilter(field_name='has_water')
    has_electricity = django_filters.BooleanFilter(field_name='has_electricity')
    is_furnished = django_filters.BooleanFilter(field_name='is_furnished')

    # Amenities (comma-separated slugs -> match ALL provided amenities)
    amenities = django_filters.CharFilter(method='filter_amenities')

    # Proximity (Step 10)
    near = django_filters.CharFilter(method='filter_near')

    class Meta:
        model = Property
        fields = [
            'category', 'category_id', 'transaction_type', 'currency',
            'city', 'neighborhood', 'country',
            'min_price', 'max_price',
            'min_bedrooms', 'max_bedrooms', 'min_bathrooms',
            'min_surface', 'max_surface',
            'has_parking', 'has_water', 'has_electricity', 'is_furnished',
            'amenities', 'near',
        ]

    def filter_amenities(self, queryset, name, value):
        """Match properties that have ALL the requested amenity slugs."""
        slugs = [s.strip() for s in value.split(',') if s.strip()]
        if not slugs:
            return queryset
        for slug in slugs:
            queryset = queryset.filter(amenities__slug=slug)
        return queryset.distinct()

    def filter_near(self, queryset, name, value):
        """
        Filter by proximity: ?near=lat,lng&radius_km=5

        Bounding-box approximation, cheap and index-friendly.
        Properties without coordinates are excluded.
        """
        try:
            radius_km = float(self.data.get('radius_km', 5))
        except (TypeError, ValueError):
            radius_km = 5.0
        radius_km = max(0.1, min(radius_km, 100.0))

        try:
            lat_str, lng_str = value.split(',')
            center_lat = float(lat_str)
            center_lng = float(lng_str)
        except (ValueError, AttributeError):
            return queryset.none()

        deg_per_km_lat = 1.0 / 111.0
        deg_per_km_lng = 1.0 / (111.0 * max(0.1, math.cos(math.radians(center_lat))))

        dlat = radius_km * deg_per_km_lat
        dlng = radius_km * deg_per_km_lng

        return queryset.filter(
            location__latitude__isnull=False,
            location__longitude__isnull=False,
            location__latitude__gte=center_lat - dlat,
            location__latitude__lte=center_lat + dlat,
            location__longitude__gte=center_lng - dlng,
            location__longitude__lte=center_lng + dlng,
        )