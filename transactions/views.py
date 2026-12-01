"""
Transaction API views.

Two surfaces:
  - TransactionOwnerViewSet : owner creates and views their own transactions
  - TransactionAdminViewSet : admin confirms / completes / cancels any transaction
"""

from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from users.permissions import IsAdminRole, IsApprovedOwner

from .models import Transaction
from .permissions import IsTransactionOwnerOrAdmin
from .serializers import (
    CancelTransactionSerializer,
    TransactionCreateSerializer,
    TransactionDetailSerializer,
    TransactionListSerializer,
)


class TransactionOwnerViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """
    GET    /api/transactions/my/          - list own transactions
    POST   /api/transactions/my/          - create a new transaction
    GET    /api/transactions/my/{id}/     - detail
    POST   /api/transactions/my/{id}/cancel/  - owner-initiated cancellation
    """
    permission_classes = [IsAuthenticated, IsApprovedOwner, IsTransactionOwnerOrAdmin]

    def get_queryset(self):
        return (
            Transaction.objects
            .filter(owner=self.request.user)
            .select_related('property_obj', 'owner', 'commission_snapshot', 'commission_record')
            .prefetch_related('property_obj__images')
        )

    def get_serializer_class(self):
        if self.action == 'create':
            return TransactionCreateSerializer
        if self.action == 'retrieve':
            return TransactionDetailSerializer
        return TransactionListSerializer

    def perform_create(self, serializer):
        serializer.save()

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        txn = self.get_object()
        serializer = CancelTransactionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get('reason', '')
        try:
            txn.cancel(reason)
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(TransactionDetailSerializer(txn).data)


class TransactionAdminViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    GET  /api/transactions/admin/                 - all transactions
    GET  /api/transactions/admin/{id}/            - detail
    POST /api/transactions/admin/{id}/confirm/    - PENDING -> CONFIRMED
    POST /api/transactions/admin/{id}/complete/   - CONFIRMED -> COMPLETED
    POST /api/transactions/admin/{id}/cancel/     - PENDING/CONFIRMED -> CANCELLED
    """
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        return (
            Transaction.objects
            .all()
            .select_related('property_obj', 'owner', 'commission_snapshot', 'commission_record')
        )

    def get_serializer_class(self):
        if self.action == 'retrieve':
            return TransactionDetailSerializer
        return TransactionListSerializer

    @action(detail=True, methods=['post'])
    def confirm(self, request, pk=None):
        txn = self.get_object()
        try:
            txn.confirm()
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(TransactionDetailSerializer(txn).data)

    @action(detail=True, methods=['post'])
    def complete(self, request, pk=None):
        txn = self.get_object()
        try:
            txn.complete()
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(TransactionDetailSerializer(txn).data)

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        txn = self.get_object()
        serializer = CancelTransactionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data.get('reason', '')
        try:
            txn.cancel(reason)
        except ValueError as e:
            raise ValidationError({'detail': str(e)})
        return Response(TransactionDetailSerializer(txn).data)