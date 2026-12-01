"""
Tests for the money-critical calculation layer.

Covers:
    - CommissionSplit math and the invariants it must preserve
    - Standard vs Nyuma cost breakdowns
    - Full orchestration of both breakdowns
    - Config singleton enforcement
    - Snapshot immutability and independence from config
    - Serializer integration (rental / sale / non-participating)

Run with: python manage.py test properties.test_calculations
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from users.models import User

from .commission_config import CommissionConfig
from .commission_snapshot import CommissionSnapshot
from .models import Category, Location, Property
from .rental_calculations import (
    ZERO,
    calculate_commission_split,
    calculate_full_breakdown,
    calculate_nyuma_cost,
    calculate_standard_cost,
    q,
)
from .serializers import PropertyDetailSerializer


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _reset_config_to_defaults():
    """Force config to canonical 20/10/70 regardless of prior state."""
    CommissionConfig.objects.all().delete(force=True) if False else None
    # Direct queryset update — bypasses model.delete() guard
    CommissionConfig.objects.update_or_create(
        pk=1,
        defaults={
            'commission_reference_months': 1,
            'client_savings_pct': Decimal('20.00'),
            'owner_incentive_pct': Decimal('10.00'),
            'nyuma_revenue_pct': Decimal('70.00'),
            'default_guarantee_months': 4,
        },
    )


def _make_owner(email='owner-calc@example.com'):
    return User.objects.create_user(email=email, password='Passw0rd!23')


def _make_category():
    cat, _ = Category.objects.get_or_create(
        slug='apartment', defaults={'name': 'Apartment'},
    )
    return cat


def _make_location():
    return Location.objects.create(country='DRC', city='Goma', neighborhood='Himbi')


def _make_rental_property(**overrides):
    defaults = {
        'owner': _make_owner(),
        'title': 'Test Apt',
        'description': 'Test.',
        'category': _make_category(),
        'transaction_type': Property.TransactionType.RENT,
        'price': Decimal('100.00'),
        'currency': 'USD',
        'location': _make_location(),
        'standard_guarantee_months': 4,
        'standard_guarantee_amount': Decimal('400.00'),
        'nyuma_participates': True,
        'nyuma_reduced_guarantee_amount': Decimal('320.00'),
        'first_month_rent_required': True,
        'other_mandatory_fees': Decimal('0.00'),
    }
    defaults.update(overrides)
    return Property.objects.create(**defaults)


# ---------------------------------------------------------------------------
# Commission split — the §16.4 canonical example
# ---------------------------------------------------------------------------

class CommissionSplitCanonicalTests(TestCase):
    def setUp(self):
        _reset_config_to_defaults()

    def test_canonical_100_dollar_rent(self):
        split = calculate_commission_split(
            monthly_rent=Decimal('100.00'),
            reference_months=1,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )
        self.assertEqual(split.reference_amount, Decimal('100.00'))
        self.assertEqual(split.client_savings_amount, Decimal('20.00'))
        self.assertEqual(split.owner_incentive_amount, Decimal('10.00'))
        self.assertEqual(split.nyuma_revenue_amount, Decimal('70.00'))

    def test_split_always_sums_to_reference(self):
        """The 3 components must equal reference_amount to the cent, always."""
        split = calculate_commission_split(
            monthly_rent=Decimal('100.00'),
            reference_months=1,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )
        total = (
            split.client_savings_amount
            + split.owner_incentive_amount
            + split.nyuma_revenue_amount
        )
        self.assertEqual(total, split.reference_amount)


class CommissionSplitBoundaryTests(TestCase):
    def test_zero_split_all_to_nyuma(self):
        split = calculate_commission_split(
            monthly_rent=Decimal('100.00'),
            reference_months=1,
            client_savings_pct=Decimal('0'),
            owner_incentive_pct=Decimal('0'),
            nyuma_revenue_pct=Decimal('100'),
        )
        self.assertEqual(split.client_savings_amount, ZERO)
        self.assertEqual(split.owner_incentive_amount, ZERO)
        self.assertEqual(split.nyuma_revenue_amount, Decimal('100.00'))

    def test_all_to_client(self):
        split = calculate_commission_split(
            monthly_rent=Decimal('100.00'),
            reference_months=1,
            client_savings_pct=Decimal('100'),
            owner_incentive_pct=Decimal('0'),
            nyuma_revenue_pct=Decimal('0'),
        )
        self.assertEqual(split.client_savings_amount, Decimal('100.00'))
        self.assertEqual(split.owner_incentive_amount, ZERO)
        self.assertEqual(split.nyuma_revenue_amount, ZERO)

    def test_thirds_sum_correctly_with_rounding(self):
        """33.33 + 33.33 + 33.34 must exactly equal 100."""
        split = calculate_commission_split(
            monthly_rent=Decimal('100.00'),
            reference_months=1,
            client_savings_pct=Decimal('33.33'),
            owner_incentive_pct=Decimal('33.33'),
            nyuma_revenue_pct=Decimal('33.34'),
        )
        total = (
            split.client_savings_amount
            + split.owner_incentive_amount
            + split.nyuma_revenue_amount
        )
        self.assertEqual(total, split.reference_amount)

    def test_odd_reference_amount_still_sums(self):
        """$33.33 rent, 3-way split — verify drift absorption."""
        split = calculate_commission_split(
            monthly_rent=Decimal('33.33'),
            reference_months=1,
            client_savings_pct=Decimal('33.33'),
            owner_incentive_pct=Decimal('33.33'),
            nyuma_revenue_pct=Decimal('33.34'),
        )
        total = (
            split.client_savings_amount
            + split.owner_incentive_amount
            + split.nyuma_revenue_amount
        )
        self.assertEqual(total, split.reference_amount)

    def test_multi_month_reference(self):
        """Reference = 2 months of rent (edge config)."""
        split = calculate_commission_split(
            monthly_rent=Decimal('100.00'),
            reference_months=2,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )
        self.assertEqual(split.reference_amount, Decimal('200.00'))
        self.assertEqual(split.client_savings_amount, Decimal('40.00'))
        self.assertEqual(split.owner_incentive_amount, Decimal('20.00'))
        self.assertEqual(split.nyuma_revenue_amount, Decimal('140.00'))


# ---------------------------------------------------------------------------
# Standard cost breakdown
# ---------------------------------------------------------------------------

class StandardCostTests(TestCase):
    def test_canonical_standard_cost(self):
        """$100 rent, 4 months, first month required, no other fees -> $600."""
        breakdown = calculate_standard_cost(
            monthly_rent=Decimal('100.00'),
            guarantee_months=4,
            guarantee_amount=None,  # compute from months
            reference_months=1,
            first_month_rent_required=True,
            other_fees=ZERO,
            currency='USD',
        )
        self.assertEqual(breakdown.guarantee_amount, Decimal('400.00'))
        self.assertEqual(breakdown.commission_amount, Decimal('100.00'))
        self.assertEqual(breakdown.first_month_rent, Decimal('100.00'))
        self.assertEqual(breakdown.other_fees, ZERO)
        self.assertEqual(breakdown.total_upfront, Decimal('600.00'))

    def test_standard_cost_without_first_month(self):
        breakdown = calculate_standard_cost(
            monthly_rent=Decimal('100.00'),
            guarantee_months=4,
            guarantee_amount=None,
            reference_months=1,
            first_month_rent_required=False,
            other_fees=ZERO,
            currency='USD',
        )
        self.assertEqual(breakdown.first_month_rent, ZERO)
        self.assertEqual(breakdown.total_upfront, Decimal('500.00'))

    def test_standard_cost_with_other_fees(self):
        breakdown = calculate_standard_cost(
            monthly_rent=Decimal('100.00'),
            guarantee_months=4,
            guarantee_amount=None,
            reference_months=1,
            first_month_rent_required=True,
            other_fees=Decimal('50.00'),
            currency='USD',
        )
        self.assertEqual(breakdown.other_fees, Decimal('50.00'))
        self.assertEqual(breakdown.total_upfront, Decimal('650.00'))

    def test_explicit_guarantee_amount_overrides_months(self):
        """If owner specifies an explicit guarantee, it wins over months*rent."""
        breakdown = calculate_standard_cost(
            monthly_rent=Decimal('100.00'),
            guarantee_months=4,
            guarantee_amount=Decimal('450.00'),  # non-standard amount
            reference_months=1,
            first_month_rent_required=True,
            other_fees=ZERO,
            currency='USD',
        )
        self.assertEqual(breakdown.guarantee_amount, Decimal('450.00'))


# ---------------------------------------------------------------------------
# Nyuma cost breakdown
# ---------------------------------------------------------------------------

class NyumaCostTests(TestCase):
    def _split(self, ref=Decimal('100.00')):
        return calculate_commission_split(
            monthly_rent=ref,
            reference_months=1,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )

    def test_canonical_nyuma_cost(self):
        """Reduced guarantee $320, client commission $80, first month $100 -> $500."""
        breakdown = calculate_nyuma_cost(
            monthly_rent=Decimal('100.00'),
            reduced_guarantee=Decimal('320.00'),
            reference_months=1,
            split=self._split(),
            first_month_rent_required=True,
            other_fees=ZERO,
            currency='USD',
        )
        self.assertEqual(breakdown.guarantee_amount, Decimal('320.00'))
        self.assertEqual(breakdown.commission_amount, Decimal('80.00'))
        self.assertEqual(breakdown.first_month_rent, Decimal('100.00'))
        self.assertEqual(breakdown.total_upfront, Decimal('500.00'))

    def test_client_commission_is_reference_minus_savings(self):
        split = self._split()
        breakdown = calculate_nyuma_cost(
            monthly_rent=Decimal('100.00'),
            reduced_guarantee=Decimal('320.00'),
            reference_months=1,
            split=split,
            first_month_rent_required=False,
            other_fees=ZERO,
            currency='USD',
        )
        expected_commission = split.reference_amount - split.client_savings_amount
        self.assertEqual(breakdown.commission_amount, expected_commission)


# ---------------------------------------------------------------------------
# Full breakdown — the orchestration
# ---------------------------------------------------------------------------

class FullBreakdownTests(TestCase):
    def test_canonical_full_breakdown_participating(self):
        result = calculate_full_breakdown(
            monthly_rent=Decimal('100.00'),
            currency='USD',
            guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            reduced_guarantee_amount=Decimal('320.00'),
            nyuma_participates=True,
            first_month_rent_required=True,
            other_fees=ZERO,
            reference_months=1,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )
        # Standard side
        self.assertEqual(result.standard.total_upfront, Decimal('600.00'))
        # Nyuma side
        self.assertEqual(result.nyuma.total_upfront, Decimal('500.00'))
        # Savings = 80 (guarantee) + 20 (commission) = 100
        self.assertEqual(result.client_total_savings, Decimal('100.00'))
        # Split
        self.assertEqual(result.commission_split.client_savings_amount, Decimal('20.00'))
        self.assertEqual(result.commission_split.owner_incentive_amount, Decimal('10.00'))
        self.assertEqual(result.commission_split.nyuma_revenue_amount, Decimal('70.00'))

    def test_full_breakdown_non_participating(self):
        """Non-participating: nyuma == standard, savings == 0."""
        result = calculate_full_breakdown(
            monthly_rent=Decimal('100.00'),
            currency='USD',
            guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            reduced_guarantee_amount=None,
            nyuma_participates=False,
            first_month_rent_required=True,
            other_fees=ZERO,
            reference_months=1,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )
        self.assertEqual(result.nyuma.total_upfront, result.standard.total_upfront)
        self.assertEqual(result.client_total_savings, ZERO)


# ---------------------------------------------------------------------------
# CommissionConfig — singleton enforcement
# ---------------------------------------------------------------------------

class CommissionConfigSingletonTests(TestCase):
    def test_load_creates_with_canonical_defaults(self):
        # Use a fresh pk=1 row; if exists, update to defaults for determinism
        _reset_config_to_defaults()
        config = CommissionConfig.load()
        self.assertEqual(config.pk, 1)
        self.assertEqual(config.client_savings_pct, Decimal('20.00'))
        self.assertEqual(config.owner_incentive_pct, Decimal('10.00'))
        self.assertEqual(config.nyuma_revenue_pct, Decimal('70.00'))
        self.assertEqual(config.commission_reference_months, 1)
        self.assertEqual(config.default_guarantee_months, 4)

    def test_load_returns_same_instance(self):
        a = CommissionConfig.load()
        b = CommissionConfig.load()
        self.assertEqual(a.pk, b.pk)

    def test_save_forces_pk_1(self):
        config = CommissionConfig.load()
        config.pk = 999
        config.save()
        config.refresh_from_db()
        self.assertEqual(config.pk, 1)
        self.assertEqual(CommissionConfig.objects.count(), 1)

    def test_delete_raises(self):
        config = CommissionConfig.load()
        with self.assertRaises(ValidationError):
            config.delete()

    def test_clean_rejects_sum_not_100(self):
        config = CommissionConfig.load()
        config.client_savings_pct = Decimal('25.00')
        config.owner_incentive_pct = Decimal('10.00')
        config.nyuma_revenue_pct = Decimal('70.00')
        # Sum = 105 -> clean() should raise
        with self.assertRaises(ValidationError):
            config.save()

    def test_valid_config_saves(self):
        config = CommissionConfig.load()
        config.client_savings_pct = Decimal('25.00')
        config.owner_incentive_pct = Decimal('10.00')
        config.nyuma_revenue_pct = Decimal('65.00')
        config.save()
        config.refresh_from_db()
        self.assertEqual(config.client_savings_pct, Decimal('25.00'))

        # Restore defaults for subsequent tests
        _reset_config_to_defaults()


# ---------------------------------------------------------------------------
# CommissionSnapshot — immutability and factory
# ---------------------------------------------------------------------------

class CommissionSnapshotTests(TestCase):
    def setUp(self):
        _reset_config_to_defaults()
        self.property = _make_rental_property()

    def test_create_from_calculation(self):
        calc = calculate_full_breakdown(
            monthly_rent=Decimal('100.00'),
            currency='USD',
            guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            reduced_guarantee_amount=Decimal('320.00'),
            nyuma_participates=True,
            first_month_rent_required=True,
            other_fees=ZERO,
            reference_months=1,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )
        snap = CommissionSnapshot.create_from_calculation(self.property, calc)
        self.assertEqual(snap.reference_amount, Decimal('100.00'))
        self.assertEqual(snap.client_savings_amount, Decimal('20.00'))
        self.assertEqual(snap.owner_incentive_amount, Decimal('10.00'))
        self.assertEqual(snap.nyuma_revenue_amount, Decimal('70.00'))
        self.assertEqual(snap.currency, 'USD')

    def test_save_refuses_update(self):
        calc = calculate_full_breakdown(
            monthly_rent=Decimal('100.00'),
            currency='USD',
            guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            reduced_guarantee_amount=Decimal('320.00'),
            nyuma_participates=True,
            first_month_rent_required=True,
            other_fees=ZERO,
            reference_months=1,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )
        snap = CommissionSnapshot.create_from_calculation(self.property, calc)
        snap.owner_incentive_amount = Decimal('999.00')
        with self.assertRaises(ValueError):
            snap.save()

    def test_snapshot_independent_of_config_change(self):
        """Requirement 16.9: changing config must not alter existing snapshots."""
        calc = calculate_full_breakdown(
            monthly_rent=Decimal('100.00'),
            currency='USD',
            guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            reduced_guarantee_amount=Decimal('320.00'),
            nyuma_participates=True,
            first_month_rent_required=True,
            other_fees=ZERO,
            reference_months=1,
            client_savings_pct=Decimal('20.00'),
            owner_incentive_pct=Decimal('10.00'),
            nyuma_revenue_pct=Decimal('70.00'),
        )
        snap = CommissionSnapshot.create_from_calculation(self.property, calc)

        # Change global config drastically
        config = CommissionConfig.load()
        config.client_savings_pct = Decimal('50.00')
        config.owner_incentive_pct = Decimal('25.00')
        config.nyuma_revenue_pct = Decimal('25.00')
        config.save()

        # Snapshot must remain unchanged
        snap.refresh_from_db()
        self.assertEqual(snap.client_savings_pct, Decimal('20.00'))
        self.assertEqual(snap.owner_incentive_pct, Decimal('10.00'))
        self.assertEqual(snap.nyuma_revenue_pct, Decimal('70.00'))

        # Restore for other tests
        _reset_config_to_defaults()


# ---------------------------------------------------------------------------
# Serializer integration
# ---------------------------------------------------------------------------

class SerializerIntegrationTests(TestCase):
    def setUp(self):
        _reset_config_to_defaults()

    def test_rental_participating_has_all_breakdowns(self):
        prop = _make_rental_property()
        data = PropertyDetailSerializer(prop).data

        self.assertIsNotNone(data['standard_cost_breakdown'])
        self.assertIsNotNone(data['nyuma_cost_breakdown'])
        self.assertIsNotNone(data['commission_split'])
        self.assertEqual(data['client_total_savings'], '100.00')

        # Spot-check standard
        self.assertEqual(data['standard_cost_breakdown']['total_upfront'], '600.00')
        self.assertEqual(data['standard_cost_breakdown']['guarantee_amount'], '400.00')
        # Spot-check Nyuma
        self.assertEqual(data['nyuma_cost_breakdown']['total_upfront'], '500.00')
        self.assertEqual(data['nyuma_cost_breakdown']['guarantee_amount'], '320.00')
        # Spot-check split
        self.assertEqual(data['commission_split']['client_savings_amount'], '20.00')
        self.assertEqual(data['commission_split']['owner_incentive_amount'], '10.00')
        self.assertEqual(data['commission_split']['nyuma_revenue_amount'], '70.00')

    def test_rental_non_participating_hides_nyuma_fields(self):
        """Requirement 16.9: must not advertise savings unless owner accepted."""
        prop = _make_rental_property(
            nyuma_participates=False,
            nyuma_reduced_guarantee_amount=None,
        )
        data = PropertyDetailSerializer(prop).data

        # Standard still computed
        self.assertIsNotNone(data['standard_cost_breakdown'])
        # Nyuma fields must be None
        self.assertIsNone(data['nyuma_cost_breakdown'])
        self.assertIsNone(data['commission_split'])
        self.assertIsNone(data['client_total_savings'])

    def test_sale_property_all_breakdowns_none(self):
        prop = _make_rental_property(
            transaction_type=Property.TransactionType.SALE,
            standard_guarantee_months=None,
            standard_guarantee_amount=None,
            nyuma_participates=False,
            nyuma_reduced_guarantee_amount=None,
        )
        data = PropertyDetailSerializer(prop).data
        self.assertIsNone(data['standard_cost_breakdown'])
        self.assertIsNone(data['nyuma_cost_breakdown'])
        self.assertIsNone(data['commission_split'])
        self.assertIsNone(data['client_total_savings'])