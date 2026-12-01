"""
Frozen record of commission split at transaction time.

Requirement §16.9: "The system must preserve the agreed terms for each
completed transaction." Even if the admin later changes CommissionConfig,
a snapshot never changes.

Two shapes exist:
  - Rental snapshot : monthly_rent + commission_reference_months are set,
                     sale_price is null.
  - Sale snapshot   : sale_price is set, monthly_rent and
                     commission_reference_months are null.
Exactly one shape is populated per row — enforced in clean() and via a
DB-level CheckConstraint.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


class CommissionSnapshot(models.Model):
    """
    Immutable record of the commission split as agreed at a specific point.

    Created when a transaction is confirmed and never updated after.
    Multiple snapshots can exist for the same property over time
    (e.g. one per transaction).
    """

    # What this snapshot describes
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.PROTECT,
        related_name='commission_snapshots',
        help_text='The property whose commission this snapshot records.',
    )

    # --- Rental shape ---
    monthly_rent = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Monthly rent at snapshot time. Null for sale snapshots.',
    )
    commission_reference_months = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text='Reference months (rental only). Null for sale snapshots.',
    )

    # --- Sale shape ---
    sale_price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text='Sale price at snapshot time. Null for rental snapshots.',
    )

    # --- Reference amount ---
    currency = models.CharField(max_length=3)
    reference_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0'))],
        help_text='Rental: monthly_rent × months. Sale: sale_price.',
    )

    # Frozen percentages (never derived from current CommissionConfig)
    client_savings_pct = models.DecimalField(max_digits=5, decimal_places=2)
    owner_incentive_pct = models.DecimalField(max_digits=5, decimal_places=2)
    nyuma_revenue_pct = models.DecimalField(max_digits=5, decimal_places=2)

    # Frozen absolute amounts
    client_savings_amount = models.DecimalField(max_digits=12, decimal_places=2)
    owner_incentive_amount = models.DecimalField(max_digits=12, decimal_places=2)
    nyuma_revenue_amount = models.DecimalField(max_digits=12, decimal_places=2)

    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name = 'Commission Snapshot'
        verbose_name_plural = 'Commission Snapshots'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['property', '-created_at']),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        monthly_rent__isnull=False,
                        commission_reference_months__isnull=False,
                        sale_price__isnull=True,
                    )
                    |
                    Q(
                        monthly_rent__isnull=True,
                        commission_reference_months__isnull=True,
                        sale_price__isnull=False,
                    )
                ),
                name='commission_snapshot_shape_exclusive',
            ),
        ]

    def __str__(self):
        if self.sale_price is not None:
            return (
                f'Snapshot #{self.pk} — {self.property.reference} '
                f'(SALE {self.sale_price})'
            )
        return (
            f'Snapshot #{self.pk} — {self.property.reference} '
            f'({self.created_at:%Y-%m-%d})'
        )

    def clean(self):
        is_rental = (
            self.monthly_rent is not None
            and self.commission_reference_months is not None
            and self.sale_price is None
        )
        is_sale = (
            self.monthly_rent is None
            and self.commission_reference_months is None
            and self.sale_price is not None
        )
        if not (is_rental or is_sale):
            raise ValidationError(
                'A snapshot must be exactly one of: '
                '(monthly_rent + commission_reference_months) or sale_price.'
            )

    def save(self, *args, **kwargs):
        # Enforce immutability after creation
        if self.pk is not None:
            raise ValueError(
                'CommissionSnapshot is immutable. Create a new snapshot instead of '
                'modifying an existing one — the historical record must never change.'
            )
        super().save(*args, **kwargs)

    # ---------- Factories ----------

    @classmethod
    def create_from_calculation(cls, property_obj, calculation, notes=''):
        """Rental factory. Called by Transaction.confirm() for RENT."""
        split = calculation.commission_split
        return cls.objects.create(
            property=property_obj,
            monthly_rent=property_obj.price,
            commission_reference_months=split.reference_months,
            sale_price=None,
            currency=property_obj.currency,
            reference_amount=split.reference_amount,
            client_savings_pct=split.client_savings_pct,
            owner_incentive_pct=split.owner_incentive_pct,
            nyuma_revenue_pct=split.nyuma_revenue_pct,
            client_savings_amount=split.client_savings_amount,
            owner_incentive_amount=split.owner_incentive_amount,
            nyuma_revenue_amount=split.nyuma_revenue_amount,
            notes=notes,
        )

    @classmethod
    def create_from_sale(
        cls,
        property_obj,
        sale_price,
        currency,
        *,
        client_savings_pct,
        owner_incentive_pct,
        nyuma_revenue_pct,
        notes='',
    ):
        """
        Sale factory. Called by Transaction.confirm() for SALE.

        The three-way split is applied to the sale price as the reference
        amount, using the same rounding / drift-absorption rules as rentals
        (all three components must sum to reference_amount exactly).
        """
        from .rental_calculations import q, ZERO

        reference = q(Decimal(sale_price))
        savings = q(reference * Decimal(client_savings_pct) / Decimal('100'))
        incentive = q(reference * Decimal(owner_incentive_pct) / Decimal('100'))
        revenue = q(reference * Decimal(nyuma_revenue_pct) / Decimal('100'))
        drift = reference - (savings + incentive + revenue)
        if drift != ZERO:
            revenue = q(revenue + drift)

        return cls.objects.create(
            property=property_obj,
            monthly_rent=None,
            commission_reference_months=None,
            sale_price=reference,
            currency=currency,
            reference_amount=reference,
            client_savings_pct=Decimal(client_savings_pct),
            owner_incentive_pct=Decimal(owner_incentive_pct),
            nyuma_revenue_pct=Decimal(nyuma_revenue_pct),
            client_savings_amount=savings,
            owner_incentive_amount=incentive,
            nyuma_revenue_amount=revenue,
            notes=notes,
        )