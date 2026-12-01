"""Serializers for analytics endpoints."""

from rest_framework import serializers


class TrackViewSerializer(serializers.Serializer):
    property = serializers.IntegerField(min_value=1)


class TrackWhatsAppClickSerializer(serializers.Serializer):
    property = serializers.IntegerField(min_value=1)


class PropertyEngagementSerializer(serializers.Serializer):
    """One row in the owner dashboard summary."""

    property_id = serializers.IntegerField()
    reference = serializers.CharField()
    title = serializers.CharField()
    view_count = serializers.IntegerField()
    whatsapp_click_count = serializers.IntegerField()


class StatusAggregateSerializer(serializers.Serializer):
    status = serializers.CharField()
    count = serializers.IntegerField()
    revenue = serializers.DecimalField(max_digits=14, decimal_places=2, allow_null=True)
    incentive = serializers.DecimalField(max_digits=14, decimal_places=2, allow_null=True)