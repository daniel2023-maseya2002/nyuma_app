"""Admin endpoints for owner lifecycle management."""

from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .admin_serializers import (
    AdminUserListSerializer,
    RejectOwnerSerializer,
    SuspendOwnerSerializer,
)
from .permissions import IsAdminRole

User = get_user_model()


def _list_owners(request):
    qs = User.objects.filter(role=User.Role.OWNER).order_by('-created_at')
    approval_status = request.query_params.get('approval_status')
    if approval_status:
        qs = qs.filter(approval_status=approval_status)
    suspended = request.query_params.get('is_suspended')
    if suspended is not None:
        qs = qs.filter(is_suspended=(suspended.lower() == 'true'))
    return qs


class AdminOwnerListView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        qs = _list_owners(request)
        return Response(AdminUserListSerializer(qs, many=True).data)


class AdminOwnerApproveView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        try:
            user = User.objects.get(pk=pk, role=User.Role.OWNER)
        except User.DoesNotExist:
            return Response({'detail': 'Owner not found.'}, status=status.HTTP_404_NOT_FOUND)
        if user.approval_status == User.ApprovalStatus.APPROVED:
            return Response({'detail': 'Owner is already approved.'}, status=status.HTTP_400_BAD_REQUEST)
        user.approve()
        return Response(AdminUserListSerializer(user).data, status=status.HTTP_200_OK)


class AdminOwnerRejectView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        try:
            user = User.objects.get(pk=pk, role=User.Role.OWNER)
        except User.DoesNotExist:
            return Response({'detail': 'Owner not found.'}, status=status.HTTP_404_NOT_FOUND)
        if user.approval_status == User.ApprovalStatus.REJECTED:
            return Response({'detail': 'Owner is already rejected.'}, status=status.HTTP_400_BAD_REQUEST)
        serializer = RejectOwnerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user.reject()
        return Response(AdminUserListSerializer(user).data, status=status.HTTP_200_OK)


class AdminOwnerSuspendView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        try:
            user = User.objects.get(pk=pk, role=User.Role.OWNER)
        except User.DoesNotExist:
            return Response({'detail': 'Owner not found.'}, status=status.HTTP_404_NOT_FOUND)
        if user.is_suspended:
            return Response({'detail': 'Owner is already suspended.'}, status=status.HTTP_400_BAD_REQUEST)
        serializer = SuspendOwnerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user.suspend(serializer.validated_data.get('reason', ''))
        return Response(AdminUserListSerializer(user).data, status=status.HTTP_200_OK)


class AdminOwnerReactivateView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        try:
            user = User.objects.get(pk=pk, role=User.Role.OWNER)
        except User.DoesNotExist:
            return Response({'detail': 'Owner not found.'}, status=status.HTTP_404_NOT_FOUND)
        if not user.is_suspended:
            return Response({'detail': 'Owner is not suspended.'}, status=status.HTTP_400_BAD_REQUEST)
        user.reactivate()
        return Response(AdminUserListSerializer(user).data, status=status.HTTP_200_OK)
