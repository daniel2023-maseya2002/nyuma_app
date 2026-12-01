"""Platform-level admin dashboard endpoint."""

from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from commissions.models import Commission
from properties.models import Property
from transactions.models import Transaction
from users.models import User
from users.permissions import IsAdminRole


ZERO_DEC = Value(0, output_field=DecimalField(max_digits=14, decimal_places=2))


class AdminDashboardView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        now = timezone.now()
        today = now.date()
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        pending_properties = Property.objects.filter(
            approval_status=Property.ApprovalStatus.PENDING,
        ).count()
        pending_owners = User.objects.filter(
            role=User.Role.OWNER,
            approval_status=User.ApprovalStatus.PENDING,
        ).count()

        overdue_commissions = Commission.objects.filter(
            status=Commission.Status.PENDING,
            due_date__lt=today,
        )
        overdue_count = overdue_commissions.count()
        overdue_revenue = overdue_commissions.aggregate(
            total=Coalesce(Sum('nyuma_revenue_amount'), ZERO_DEC),
        )['total']

        revenue_mtd = Commission.objects.filter(
            status=Commission.Status.PAID,
            paid_at__gte=month_start,
        ).aggregate(
            total=Coalesce(Sum('nyuma_revenue_amount'), ZERO_DEC),
        )['total']

        active_transactions = Transaction.objects.filter(
            status__in=[Transaction.Status.CONFIRMED, Transaction.Status.COMPLETED],
        ).count()

        total_properties = Property.objects.count()
        total_owners = User.objects.filter(role=User.Role.OWNER).count()
        total_transactions = Transaction.objects.count()
        total_commissions = Commission.objects.count()

        recent = []
        for p in Property.objects.order_by('-created_at')[:5]:
            recent.append({
                'type': 'property', 'id': p.pk, 'reference': p.reference,
                'title': p.title, 'status': p.approval_status,
                'created_at': p.created_at,
            })
        for t in Transaction.objects.order_by('-created_at')[:5]:
            recent.append({
                'type': 'transaction', 'id': t.pk, 'reference': t.reference,
                'status': t.status, 'created_at': t.created_at,
            })
        for c in Commission.objects.order_by('-created_at')[:5]:
            recent.append({
                'type': 'commission', 'id': c.pk,
                'transaction': c.transaction_id, 'status': c.status,
                'created_at': c.created_at,
            })
        recent.sort(key=lambda e: e['created_at'], reverse=True)
        recent = recent[:10]

        return Response({
            'as_of': now.isoformat(),
            'pending': {
                'properties_awaiting_approval': pending_properties,
                'owners_awaiting_approval': pending_owners,
                'commissions_overdue': overdue_count,
            },
            'money': {
                'overdue_nyuma_revenue': str(overdue_revenue),
                'paid_nyuma_revenue_mtd': str(revenue_mtd),
            },
            'activity': {
                'active_transactions': active_transactions,
                'total_properties': total_properties,
                'total_owners': total_owners,
                'total_transactions': total_transactions,
                'total_commissions': total_commissions,
            },
            'recent': [
                {**e, 'created_at': e['created_at'].isoformat()}
                for e in recent
            ],
        })
