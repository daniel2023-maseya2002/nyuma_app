"""
Commission records.

A Commission tracks the lifecycle of money owed to Nyuma from a completed
transaction:

    PENDING   -> created at transaction completion
    OVERDUE   -> past due_date, still unpaid
    PAID      -> admin recorded the payment
    CANCELLED -> admin voided (only before payment)

Key design principles:
  - Amounts are FROZEN at creation by copying from the transaction's
    CommissionSnapshot. Never re-derived from current config (requirement 16.9).
  - due_date is derived from completed_at + CommissionConfig.grace_days
    at creation time.
  - The snapshot remains the source of truth; Commission is the operational
    tracker.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Commission(models.Model):

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        PAID = 'PAID', 'Paid'
        OVERDUE = 'OVERDUE', 'Overdue'
        CANCELLED = 'CANCELLED', 'Cancelled'

    # ---- Source relationships ----
    transaction = models.OneToOneField(
        'transactions.Transaction',
        on_delete=models.PROTECT,
        related_name='commission',
        help_text='The transaction this commission belongs to.',
    )
    snapshot = models.ForeignKey(
        'properties.CommissionSnapshot',
        on_delete=models.PROTECT,
        related_name='commissions',
        help_text='The frozen split at confirmation time. Amounts were copied from here.',
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='commissions',
        help_text='The owner who owes this commission (denormalized for queries).',
    )

    # ---- Frozen amounts (copied from snapshot at creation) ----
    owner_incentive_amount = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0'))],
    )
    nyuma_revenue_amount = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0'))],
    )
    client_savings_amount = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0'))],
    )
    currency = models.CharField(max_length=3)

    # ---- Lifecycle ----
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    due_date = models.DateField(
        help_text='Date on/after which an unpaid commission becomes OVERDUE.',
    )
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_reference = models.CharField(max_length=120, blank=True)
    payment_method = models.CharField(max_length=64, blank=True)
    payment_notes = models.TextField(blank=True)

    # ---- Cancellation ----
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True)

    # ---- Timestamps ----
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Commission'
        verbose_name_plural = 'Commissions'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'due_date']),
            models.Index(fields=['owner', 'status']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f'Commission for {self.transaction.reference} ({self.status})'

    # ---------- Factory ----------

    @classmethod
    def create_from_transaction(cls, transaction):
        """
        Create a Commission from a completed transaction.

        Uses the transaction's frozen CommissionSnapshot as the sole source
        of amounts. Never re-derives from current config (requirement 16.9).

        Raises if:
          - transaction is not COMPLETED
          - transaction has no snapshot
          - a Commission already exists for this transaction
        """
        from transactions.models import Transaction

        if transaction.status != Transaction.Status.COMPLETED:
            raise ValueError(
                f'Cannot create commission for transaction in status '
                f'{transaction.status}. Only COMPLETED transactions can have commissions.'
            )
        if transaction.commission_snapshot is None:
            raise ValueError(
                'Transaction has no commission snapshot. '
                'Confirm the transaction before completing it.'
            )
        if cls.objects.filter(transaction=transaction).exists():
            raise ValueError(
                f'A commission already exists for transaction {transaction.reference}.'
            )

        from properties.commission_config import CommissionConfig
        config = CommissionConfig.load()
        snapshot = transaction.commission_snapshot

        due_date = (
            transaction.completed_at.date()
            if transaction.completed_at
            else timezone.now().date()
        )
        due_date = due_date + timezone.timedelta(days=config.grace_days)

        return cls.objects.create(
            transaction=transaction,
            snapshot=snapshot,
            owner=transaction.owner,
            owner_incentive_amount=snapshot.owner_incentive_amount,
            nyuma_revenue_amount=snapshot.nyuma_revenue_amount,
            client_savings_amount=snapshot.client_savings_amount,
            currency=snapshot.currency,
            status=cls.Status.PENDING,
            due_date=due_date,
        )

    # ---------- Lifecycle transitions ----------

    def mark_paid(self, payment_reference='', payment_method='', payment_notes=''):
        """Admin records payment. Only allowed from PENDING or OVERDUE."""
        if self.status not in (self.Status.PENDING, self.Status.OVERDUE):
            raise ValueError(
                f'Cannot mark {self.status} commission as paid.'
            )
        self.status = self.Status.PAID
        self.paid_at = timezone.now()
        self.payment_reference = payment_reference
        self.payment_method = payment_method
        self.payment_notes = payment_notes
        self.save(update_fields=[
            'status', 'paid_at', 'payment_reference', 'payment_method',
            'payment_notes', 'updated_at',
        ])

    def mark_overdue(self):
        """Manually flip to OVERDUE (used when a scheduled job hasn't run)."""
        if self.status != self.Status.PENDING:
            raise ValueError(
                f'Cannot mark {self.status} commission as overdue. '
                f'Only PENDING commissions can become OVERDUE.'
            )
        self.status = self.Status.OVERDUE
        self.save(update_fields=['status', 'updated_at'])

    def cancel(self, reason=''):
        """Void the commission. Only allowed from PENDING or OVERDUE."""
        if self.status not in (self.Status.PENDING, self.Status.OVERDUE):
            raise ValueError(
                f'Cannot cancel {self.status} commission.'
            )
        self.status = self.Status.CANCELLED
        self.cancelled_at = timezone.now()
        self.cancellation_reason = reason
        self.save(update_fields=[
            'status', 'cancelled_at', 'cancellation_reason', 'updated_at',
        ])

    # ---------- Helpers ----------

    @property
    def is_outstanding(self):
        """True if the commission is still owed."""
        return self.status in (self.Status.PENDING, self.Status.OVERDUE)

    @property
    def total_reference_amount(self):
        """The three components sum to this — must equal snapshot.reference_amount."""
        return (
            self.owner_incentive_amount
            + self.nyuma_revenue_amount
            + self.client_savings_amount
        )