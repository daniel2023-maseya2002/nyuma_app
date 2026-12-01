"""
Analytics API views.

Public (no auth):
  POST /api/analytics/track-view/            { property: <id> }
  POST /api/analytics/track-whatsapp-click/  { property: <id> }

Owner (JWT):
  GET  /api/analytics/my/summary/            per-property engagement totals

Admin (JWT):
  GET  /api/analytics/admin/summary/         platform-wide aggregates
"""

from django.db.models import Count, DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from commissions.models import Commission
from properties.models import Property
from users.permissions import IsAdminRole

from .models import ViewModel, WhatsAppClick
from .serializers import (
    PropertyEngagementSerializer,
    TrackViewSerializer,
    TrackWhatsAppClickSerializer,
)


ZERO_DEC = Value(0, output_field=DecimalField(max_digits=14, decimal_places=2))


def _extract_ip(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


def _extract_ua(request):
    return request.META.get('HTTP_USER_AGENT', '')[:500]


class TrackViewView(APIView):
    """
    POST /api/analytics/track-view/

    Public. Increments the Property.view_count via signal.
    Does not fail if the property is not publicly visible (the client
    wouldn't be able to reach it through the public API anyway).
    """

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = TrackViewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        prop = get_object_or_404(Property, pk=serializer.validated_data['property'])

        viewer = request.user if request.user.is_authenticated else None
        ViewModel.objects.create(
            property=prop,
            ip_address=_extract_ip(request),
            user_agent=_extract_ua(request),
            viewer=viewer,
        )
        # No response body needed — the counter update is the side effect
        return Response(status=status.HTTP_204_NO_CONTENT)


class TrackWhatsAppClickView(APIView):
    """
    POST /api/analytics/track-whatsapp-click/

    Public. Increments the Property.whatsapp_click_count via signal.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = TrackWhatsAppClickSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        prop = get_object_or_404(Property, pk=serializer.validated_data['property'])

        WhatsAppClick.objects.create(
            property=prop,
            ip_address=_extract_ip(request),
            user_agent=_extract_ua(request),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyEngagementSummaryView(APIView):
    """
    GET /api/analytics/my/summary/

    Per-property view/click totals for the authenticated owner.
    Returns properties even with zero engagement so the dashboard can render
    a complete table.
    """

    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        qs = (
            Property.objects
            .filter(owner=request.user)
            .annotate(
                view_count_annotated=Count('views', distinct=True),
                whatsapp_click_count_annotated=Count('whatsapp_clicks', distinct=True),
            )
            .order_by('-view_count_annotated', '-created_at')
        )

        data = [
            {
                'property_id': p.pk,
                'reference': p.reference,
                'title': p.title,
                'view_count': p.view_count_annotated,
                'whatsapp_click_count': p.whatsapp_click_count_annotated,
            }
            for p in qs
        ]
        serializer = PropertyEngagementSerializer(data, many=True)
        return Response(serializer.data)


class AdminAnalyticsSummaryView(APIView):
    """
    GET /api/analytics/admin/summary/

    Platform-wide aggregates:
      - total_properties, total_owners
      - total_views, total_whatsapp_clicks
      - top 10 properties by views
      - engagement by city
      - commission totals by status
    """

    permission_classes = [IsAdminRole]

    def get(self, request):
        from users.models import User

        total_properties = Property.objects.count()
        total_owners = User.objects.filter(role='OWNER').count()
        total_views = ViewModel.objects.count()
        total_whatsapp_clicks = WhatsAppClick.objects.count()

        top_qs = (
            Property.objects
            .annotate(
                view_count_annotated=Count('views', distinct=True),
                whatsapp_click_count_annotated=Count('whatsapp_clicks', distinct=True),
            )
            .filter(view_count_annotated__gt=0)
            .order_by('-view_count_annotated')[:10]
        )
        top = [
            {
                'property_id': p.pk,
                'reference': p.reference,
                'title': p.title,
                'view_count': p.view_count_annotated,
                'whatsapp_click_count': p.whatsapp_click_count_annotated,
            }
            for p in top_qs
        ]

        by_city_qs = (
            ViewModel.objects
            .values(city=F('property__location__city'))
            .annotate(views=Count('id'))
            .order_by('-views')[:20]
        )
        by_city = list(by_city_qs)

        commission_by_status = list(
            Commission.objects
            .values('status')
            .annotate(
                count=Count('id'),
                revenue=Coalesce(Sum('nyuma_revenue_amount'), ZERO_DEC),
                incentive=Coalesce(Sum('owner_incentive_amount'), ZERO_DEC),
            )
            .order_by('status')
        )

        return Response({
            'totals': {
                'total_properties': total_properties,
                'total_owners': total_owners,
                'total_views': total_views,
                'total_whatsapp_clicks': total_whatsapp_clicks,
            },
            'top_properties_by_views': top,
            'views_by_city': by_city,
            'commissions_by_status': commission_by_status,
        })