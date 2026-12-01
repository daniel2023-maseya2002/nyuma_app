"""
Commission API views.

Two surfaces:
  - CommissionOwnerViewSet : owners see their own commissions (read-only)
  - CommissionAdminViewSet : admins manage all commissions
"""

from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from users.permissions import IsAdminRole

from .models import Commission
from .serializers import (
    CancelCommissionSerializer,
    CommissionDetailSerializer,
    CommissionListSerializer,
    MarkPaidSerializer,
)


class CommissionOwnerViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    GET /api/commissions/my/         - list own commissions
    GET /api/commissions/my/{id}/    - detail
    """
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            Commission.objects
            .filter(owner=self.request.user)
            .select_related('transaction', 'transaction__property_obj', 'snapshot', 'owner')
        )

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return CommissionDetailSerializer
        return CommissionListSerializer


class CommissionAdminViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    GET  /api/commissions/admin/                  - list all
    GET  /api/commissions/admin/{id}/             - detail
    POST /api/commissions/admin/{id}/mark-paid/   - record payment
    POST /api/commissions/admin/{id}/mark-overdue/ - manual overdue flip
    POST /api/commissions/admin/{id}/cancel/      - void
    GET  /api/commissions/admin/summary/          - aggregate counts and totals
    """
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        qs = (
            Commission.objects
            .all()
            .select_related('transaction', 'transaction__property_obj', 'snapshot', 'owner')
        )
        # Optional status filter
        status_filter = self.request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        return qs

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return CommissionDetailSerializer
        return CommissionListSerializer

    @action(detail=True, methods=['post'], url_path='mark-paid')
    def mark_paid(self, request, pk=None):
        commission = self.get_object()
        serializer = MarkPaidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            commission.mark_paid(
                payment_reference=serializer.validated_data.get('payment_reference', ''),
                payment_method=serializer.validated_data.get('payment_method', ''),
                payment_notes=serializer.validated_data.get('payment_notes', ''),
            )
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(CommissionDetailSerializer(commission).data)

    @action(detail=True, methods=['post'], url_path='mark-overdue')
    def mark_overdue(self, request, pk=None):
        commission = self.get_object()
        try:
            commission.mark_overdue()
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(CommissionDetailSerializer(commission).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        commission = self.get_object()
        serializer = CancelCommissionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            commission.cancel(serializer.validated_data.get('reason', ''))
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(CommissionDetailSerializer(commission).data)

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """Aggregate counts and totals by status. Useful for the dashboard."""
        from django.db.models import Sum, Count

        qs = Commission.objects.all()
        by_status = qs.values('status').annotate(
            count=Count('id'),
            revenue=Sum('nyuma_revenue_amount'),
            incentive=Sum('owner_incentive_amount'),
        )

        totals = {
            'total_commissions': qs.count(),
            'by_status': list(by_status),
        }
        return Response(totals)

    @action(detail=False, methods=['post'], url_path='sweep-overdue')
    def sweep_overdue(self, request):
        """
        POST /api/commissions/admin/sweep-overdue/

        Bulk-flip all PENDING commissions whose due_date has passed to OVERDUE.
        Returns the number of commissions affected. Idempotent â€” safe to call
        repeatedly (once flipped to OVERDUE, they're no longer PENDING).
        """
        from django.utils import timezone

        today = timezone.now().date()
        qs = Commission.objects.filter(
            status=Commission.Status.PENDING,
            due_date__lt=today,
        )
        count = qs.count()
        qs.update(status=Commission.Status.OVERDUE)
        return Response({'updated': count, 'as_of': today.isoformat()})