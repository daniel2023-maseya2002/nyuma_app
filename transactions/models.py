"""
Transaction records for completed rental and sale deals.

A Transaction has a two-phase lifecycle:
    PENDING    -> created by owner, not yet confirmed
    CONFIRMED  -> owner asserts the deal is real; CommissionSnapshot is created
    COMPLETED  -> admin confirms money settled
    CANCELLED  -> either party or admin cancels (terminal)

Rental-specific fields live in RentalTerms.
Sale-specific fields live in SaleTerms.
Both are OneToOne to Transaction -- the schema makes invalid state impossible.

Client identity is stored denormalized (name + phone) because clients have
no accounts per requirements 3.

Naming note:
    The FK to properties.Property is named `property_obj` (not `property`)
    to avoid shadowing Python's builtin `property` decorator inside this
    class body. This is a well-known Django footgun.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from properties.commission_snapshot import CommissionSnapshot
from properties.models import Property
from properties.rental_calculations import calculate_full_breakdown


class Transaction(models.Model):

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending Confirmation'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    class TransactionType(models.TextChoices):
        RENT = 'RENT', 'Rental'
        SALE = 'SALE', 'Sale'

    # --- Ownership / property ---
    property_obj = models.ForeignKey(
        Property,
        on_delete=models.PROTECT,
        related_name='transactions',
        help_text='The property being transacted.',
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='transactions',
        help_text='Owner at time of transaction (denormalized for audit).',
    )

    transaction_type = models.CharField(
        max_length=8,
        choices=TransactionType.choices,
        db_index=True,
    )
    reference = models.CharField(
        max_length=24,
        unique=True,
        blank=True,
        help_text='Auto-generated reference like TXN-1001.',
    )

    # --- Client identity (denormalized -- clients have no accounts) ---
    client_name = models.CharField(max_length=160)
    client_phone = models.CharField(max_length=30)
    client_email = models.EmailField(blank=True)

    # --- Lifecycle ---
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )

    # --- Metadata ---
    notes = models.TextField(blank=True)
    cancellation_reason = models.TextField(blank=True)

    # --- Timestamps ---
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Frozen commission split at CONFIRMED. Nullable because there are no
    # snapshots for PENDING/CANCELLED transactions.
    commission_snapshot = models.OneToOneField(
        CommissionSnapshot,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='transaction',
        help_text='Frozen commission split at confirmation time.',
    )

    # Commission record from Step 7.
    commission_record = models.ForeignKey(
        'commissions.Commission',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='transactions',
        help_text='Commission owed for this transaction. Filled in Step 7.',
    )

    class Meta:
        verbose_name = 'Transaction'
        verbose_name_plural = 'Transactions'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['owner', 'status']),
            models.Index(fields=['property_obj', 'status']),
            models.Index(fields=['transaction_type', 'status']),
        ]

    def __str__(self):
        return f'{self.reference or "?"} -- {self.client_name} ({self.get_status_display()})'

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = self._generate_reference()
        if not self.owner_id and self.property_obj_id:
            self.owner = self.property_obj.owner
        super().save(*args, **kwargs)

    def _generate_reference(self):
        """Generate unique TXN-1001, TXN-1002, ..."""
        prefix = 'TXN-'
        existing = Transaction.objects.filter(
            reference__startswith=prefix,
        ).values_list('reference', flat=True)
        nums = set()
        for ref in existing:
            try:
                nums.add(int(ref[len(prefix):]))
            except (TypeError, ValueError):
                continue
        candidate = 1001
        while candidate in nums:
            candidate += 1
        return f'{prefix}{candidate}'

    # ---------- Status transitions ----------

    def confirm(self):
        """
        Transition PENDING -> CONFIRMED.
        Creates the CommissionSnapshot from current CommissionConfig.
        Raises if already confirmed/completed/cancelled.

        Rental transactions get a rental-shaped snapshot
        (monthly_rent + commission_reference_months).
        Sale transactions get a sale-shaped snapshot (sale_price).
        """
        if self.status != self.Status.PENDING:
            raise ValueError(
                f'Cannot confirm a transaction with status {self.status}.'
            )

        if not self.property_obj.is_publicly_visible:
            raise ValueError(
                'Cannot confirm: property is not publicly visible '
                '(not approved, not active, or not available).'
            )

        conflicting = Transaction.objects.filter(
            property_obj=self.property_obj,
            status__in=[self.Status.CONFIRMED, self.Status.COMPLETED],
        ).exclude(pk=self.pk)
        if conflicting.exists():
            raise ValueError(
                'Another confirmed or completed transaction already exists '
                'for this property.'
            )

        from properties.commission_config import CommissionConfig
        config = CommissionConfig.load()

        if self.transaction_type == self.TransactionType.RENT:
            calc = calculate_full_breakdown(
                monthly_rent=self.property_obj.price,
                currency=self.property_obj.currency,
                guarantee_months=self.rental_terms.guarantee_months,
                standard_guarantee_amount=self.rental_terms.standard_guarantee_amount,
                reduced_guarantee_amount=self.rental_terms.reduced_guarantee_amount,
                nyuma_participates=self.rental_terms.nyuma_participates,
                first_month_rent_required=self.rental_terms.first_month_rent_required,
                other_fees=self.rental_terms.other_fees,
                reference_months=config.commission_reference_months,
                client_savings_pct=config.client_savings_pct,
                owner_incentive_pct=config.owner_incentive_pct,
                nyuma_revenue_pct=config.nyuma_revenue_pct,
            )
            snapshot = CommissionSnapshot.create_from_calculation(
                self.property_obj, calc,
                notes=f'Created from transaction {self.reference}',
            )
            self.commission_snapshot = snapshot
        else:  # SALE
            snapshot = CommissionSnapshot.create_from_sale(
                property_obj=self.property_obj,
                sale_price=self.sale_terms.sale_price,
                currency=self.property_obj.currency,
                client_savings_pct=config.client_savings_pct,
                owner_incentive_pct=config.owner_incentive_pct,
                nyuma_revenue_pct=config.nyuma_revenue_pct,
                notes=f'Created from transaction {self.reference}',
            )
            self.commission_snapshot = snapshot

        self.status = self.Status.CONFIRMED
        self.confirmed_at = timezone.now()
        self.save(update_fields=[
            'status', 'confirmed_at', 'commission_snapshot',
        ])

    def complete(self):
        """Transition CONFIRMED -> COMPLETED (admin marks money settled)."""
        if self.status != self.Status.CONFIRMED:
            raise ValueError(
                f'Cannot complete a transaction with status {self.status}. '
                'Only CONFIRMED transactions can be completed.'
            )
        self.status = self.Status.COMPLETED
        self.completed_at = timezone.now()
        self.save(update_fields=['status', 'completed_at'])

        # Mark property as rented/sold
        if self.transaction_type == self.TransactionType.RENT:
            self.property_obj.mark_rented()
        else:
            self.property_obj.mark_sold()

        # Create the commission record from the frozen snapshot.
        # Defensive integrity check: a CONFIRMED transaction must have a snapshot.
        from commissions.models import Commission
        if self.commission_record is None:
            if self.commission_snapshot is None:
                raise ValueError(
                    f'Confirmed {self.transaction_type} transaction '
                    f'{self.reference} has no commission snapshot — '
                    f'data integrity error in confirm().'
                )
            commission = Commission.create_from_transaction(self)
            self.commission_record = commission
            self.save(update_fields=['commission_record'])

    def cancel(self, reason=''):
        """Cancel the transaction. Allowed from PENDING or CONFIRMED only."""
        if self.status in (self.Status.COMPLETED, self.Status.CANCELLED):
            raise ValueError(
                f'Cannot cancel a transaction with status {self.status}.'
            )
        self.status = self.Status.CANCELLED
        self.cancellation_reason = reason
        self.cancelled_at = timezone.now()
        self.save(update_fields=[
            'status', 'cancellation_reason', 'cancelled_at',
        ])

    @property
    def is_active(self):
        """A transaction is 'active' when it occupies the property."""
        return self.status in (self.Status.CONFIRMED, self.Status.COMPLETED)


# ---------------------------------------------------------------------------
# Rental terms
# ---------------------------------------------------------------------------

class RentalTerms(models.Model):
    """
    Rental-specific fields. Exactly one row per RENT transaction.
    """

    transaction = models.OneToOneField(
        Transaction,
        on_delete=models.CASCADE,
        related_name='rental_terms',
    )

    guarantee_months = models.PositiveSmallIntegerField(
        help_text='Number of months required as guarantee.',
    )
    standard_guarantee_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0'))],
        help_text='Standard guarantee amount (typically months x monthly rent).',
    )
    nyuma_participates = models.BooleanField(
        default=False,
        help_text='Whether the property is offered under the Nyuma savings program.',
    )
    reduced_guarantee_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0'))],
        help_text='Reduced guarantee amount when nyuma_participates=True.',
    )
    first_month_rent_required = models.BooleanField(default=True)
    other_fees = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0'))],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Rental Terms'
        verbose_name_plural = 'Rental Terms'

    def __str__(self):
        return f'RentalTerms for {self.transaction.reference}'

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.nyuma_participates and self.reduced_guarantee_amount is None:
            raise ValidationError({
                'reduced_guarantee_amount':
                    'Required when nyuma_participates=True.'
            })
        if not self.nyuma_participates and self.reduced_guarantee_amount is not None:
            raise ValidationError({
                'reduced_guarantee_amount':
                    'Must be empty when nyuma_participates=False.'
            })
        if (
            self.reduced_guarantee_amount is not None
            and self.reduced_guarantee_amount >= self.standard_guarantee_amount
        ):
            raise ValidationError({
                'reduced_guarantee_amount':
                    'Must be strictly lower than standard_guarantee_amount.'
            })


# ---------------------------------------------------------------------------
# Sale terms
# ---------------------------------------------------------------------------

class SaleTerms(models.Model):
    """
    Sale-specific fields. Exactly one row per SALE transaction.
    """

    transaction = models.OneToOneField(
        Transaction,
        on_delete=models.CASCADE,
        related_name='sale_terms',
    )

    sale_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Agreed final sale price.',
    )
    deposit_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0'))],
        help_text='Deposit already paid at confirmation.',
    )
    other_fees = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0'))],
    )
    notes = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Sale Terms'
        verbose_name_plural = 'Sale Terms'

    def __str__(self):
        return f'SaleTerms for {self.transaction.reference}'