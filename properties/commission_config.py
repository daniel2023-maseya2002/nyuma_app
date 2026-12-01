"""
Singleton config for Nyuma commission economics.

The requirement is explicit (§16.4, §16.9): commission percentages must be
configurable by the administrator and must not be hardcoded. This model
implements that requirement.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models


class CommissionConfig(models.Model):
    """
    Singleton row — use `CommissionConfig.load()` to fetch it. The first call
    creates a row with default values matching the requirements example (§16.4):

        client_savings_pct = 20
        owner_incentive_pct = 10
        nyuma_revenue_pct = 70

    These three must always sum to 100 (validated in `clean()` and `save()`).
    """

    # Reference: how many months of rent equal the standard commission.
    # In DRC, one month's rent is the standard (see §16.4).
    commission_reference_months = models.PositiveSmallIntegerField(
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(12)],
        help_text='Months of rent used as the commission reference (default 1).',
    )

    # Percentages of the reference commission (must sum to 100)
    client_savings_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('20.00'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
        help_text='% of reference commission saved by the client (e.g. 20).',
    )
    owner_incentive_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('10.00'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
        help_text='% of reference commission paid to owner as incentive (e.g. 10).',
    )
    nyuma_revenue_pct = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('70.00'),
        validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))],
        help_text='% of reference commission retained by Nyuma (e.g. 70).',
    )

    # Default guarantee months when an owner has not specified their own
    default_guarantee_months = models.PositiveSmallIntegerField(
        default=4,
        validators=[MinValueValidator(0), MaxValueValidator(24)],
        help_text='Fallback guarantee months for new rental listings.',
    )

    grace_days = models.PositiveSmallIntegerField(
    default=30,
    validators=[MinValueValidator(0), MaxValueValidator(180)],
    help_text='Days after transaction completion before commission becomes overdue.',
    )

    # Metadata
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Commission Configuration'
        verbose_name_plural = 'Commission Configuration'

    def clean(self):
        total = self.client_savings_pct + self.owner_incentive_pct + self.nyuma_revenue_pct
        if total != Decimal('100.00'):
            raise ValidationError(
                f'Percentages must sum to exactly 100. '
                f'Current sum: {total}. '
                f'(client_savings_pct + owner_incentive_pct + nyuma_revenue_pct)'
            )

    def save(self, *args, **kwargs):
        # Enforce singleton: pk always 1
        self.pk = 1
        self.clean()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        # Never allow deletion — use the admin to edit values instead
        raise ValidationError(
            'CommissionConfig is a singleton. Update its values instead of deleting.'
        )

    @classmethod
    def load(cls):
        """
        Return the singleton row. Create it with defaults on first access.
        Always returns exactly one instance.
        """
        instance, _created = cls.objects.get_or_create(pk=1)
        return instance

    def __str__(self):
        return 'Commission Configuration (singleton)'