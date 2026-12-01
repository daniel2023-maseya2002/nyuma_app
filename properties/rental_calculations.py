"""
Pure calculation module for rental cost breakdowns and Nyuma commission splits.

Design principles:
  - No database access (all inputs passed in)
  - No side effects (returns dataclasses)
  - All arithmetic in Decimal, quantized to 2 places, ROUND_HALF_UP
  - Reusable by PropertyDetailSerializer (display), Step 6 (transaction creation),
    and Step 7 (commission management)

This is the single source of truth for "how much does the client pay?"
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

TWO_PLACES = Decimal('0.01')
ZERO = Decimal('0.00')


def q(amount: Decimal) -> Decimal:
    """Quantize to 2 decimal places using ROUND_HALF_UP (the money standard)."""
    return Decimal(amount).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CommissionSplit:
    """The three-way split of the reference commission."""
    reference_months: int
    reference_amount: Decimal
    client_savings_pct: Decimal
    owner_incentive_pct: Decimal
    nyuma_revenue_pct: Decimal
    client_savings_amount: Decimal
    owner_incentive_amount: Decimal
    nyuma_revenue_amount: Decimal


@dataclass(frozen=True)
class CostBreakdown:
    """Cost breakdown shown to the client before they contact the owner."""
    guarantee_amount: Decimal
    commission_amount: Decimal
    first_month_rent: Decimal
    other_fees: Decimal
    total_upfront: Decimal
    currency: str


@dataclass(frozen=True)
class NyumaCalculation:
    """Full Nyuma-side result: both breakdowns + the commission split."""
    standard: CostBreakdown
    nyuma: CostBreakdown
    commission_split: CommissionSplit
    # How much the client saves compared to standard
    client_total_savings: Decimal


# ---------------------------------------------------------------------------
# Core calculations
# ---------------------------------------------------------------------------

def calculate_commission_split(
    monthly_rent: Decimal,
    reference_months: int,
    client_savings_pct: Decimal,
    owner_incentive_pct: Decimal,
    nyuma_revenue_pct: Decimal,
) -> CommissionSplit:
    """
    Split the reference commission into the three components.

    Example (§16.4):
        monthly_rent = 100, reference_months = 1, split = 20/10/70
        reference_amount     = 100.00
        client_savings_amount =  20.00
        owner_incentive_amount = 10.00
        nyuma_revenue_amount   = 70.00
    """
    reference_amount = q(Decimal(monthly_rent) * Decimal(reference_months))

    # Convert percentages back to decimals for arithmetic clarity
    savings = q(reference_amount * Decimal(client_savings_pct) / Decimal('100'))
    incentive = q(reference_amount * Decimal(owner_incentive_pct) / Decimal('100'))
    revenue = q(reference_amount * Decimal(nyuma_revenue_pct) / Decimal('100'))

    # Rounding-remainder guard: ensure the three components sum to the reference.
    # ROUND_HALF_UP of 3 components can drift by 0.01; assign the remainder
    # to Nyuma (the flexible side).
    drift = reference_amount - (savings + incentive + revenue)
    if drift != ZERO:
        revenue = q(revenue + drift)

    return CommissionSplit(
        reference_months=reference_months,
        reference_amount=reference_amount,
        client_savings_pct=Decimal(client_savings_pct),
        owner_incentive_pct=Decimal(owner_incentive_pct),
        nyuma_revenue_pct=Decimal(nyuma_revenue_pct),
        client_savings_amount=savings,
        owner_incentive_amount=incentive,
        nyuma_revenue_amount=revenue,
    )


def calculate_standard_cost(
    monthly_rent: Decimal,
    guarantee_months: int,
    guarantee_amount: Decimal | None,
    reference_months: int,
    first_month_rent_required: bool,
    other_fees: Decimal,
    currency: str,
) -> CostBreakdown:
    """
    Standard (non-Nyuma) cost breakdown.

    - guarantee_amount: if not provided, computed as monthly_rent × months.
    - commission_amount: monthly_rent × reference_months (no savings applied).
    """
    rent = Decimal(monthly_rent)
    months = int(guarantee_months)

    if guarantee_amount is None:
        guarantee = q(rent * Decimal(months))
    else:
        guarantee = q(Decimal(guarantee_amount))

    commission = q(rent * Decimal(reference_months))
    first_month = q(rent) if first_month_rent_required else ZERO
    fees = q(Decimal(other_fees)) if other_fees else ZERO

    total = q(guarantee + commission + first_month + fees)

    return CostBreakdown(
        guarantee_amount=guarantee,
        commission_amount=commission,
        first_month_rent=first_month,
        other_fees=fees,
        total_upfront=total,
        currency=currency,
    )


def calculate_nyuma_cost(
    monthly_rent: Decimal,
    reduced_guarantee: Decimal,
    reference_months: int,
    split: CommissionSplit,
    first_month_rent_required: bool,
    other_fees: Decimal,
    currency: str,
) -> CostBreakdown:
    """
    Nyuma-participating cost breakdown.

    Client pays:
      - reduced guarantee
      - commission = reference_amount - client_savings_amount
      - first month rent (if applicable)
      - other mandatory fees

    Example (§16.4):
        reduced_guarantee = 320
        reference_amount  = 100
        client_savings    = 20
        client_commission = 80
        first_month       = 100 (if applicable)
        other_fees        = 0
        total_upfront     = 500
    """
    rent = Decimal(monthly_rent)
    reduced_g = q(Decimal(reduced_guarantee))
    client_commission = q(split.reference_amount - split.client_savings_amount)
    first_month = q(rent) if first_month_rent_required else ZERO
    fees = q(Decimal(other_fees)) if other_fees else ZERO

    total = q(reduced_g + client_commission + first_month + fees)

    return CostBreakdown(
        guarantee_amount=reduced_g,
        commission_amount=client_commission,
        first_month_rent=first_month,
        other_fees=fees,
        total_upfront=total,
        currency=currency,
    )


def calculate_full_breakdown(
    *,
    monthly_rent: Decimal,
    currency: str,
    guarantee_months: int,
    standard_guarantee_amount: Decimal | None,
    reduced_guarantee_amount: Decimal | None,
    nyuma_participates: bool,
    first_month_rent_required: bool,
    other_fees: Decimal,
    reference_months: int,
    client_savings_pct: Decimal,
    owner_incentive_pct: Decimal,
    nyuma_revenue_pct: Decimal,
) -> NyumaCalculation:
    """
    Orchestrate all three calculations in one call.

    Returns both standard and Nyuma cost breakdowns plus the commission split.
    The `client_total_savings` is:
        (standard_guarantee - reduced_guarantee) + client_savings_amount
    """
    standard = calculate_standard_cost(
        monthly_rent=monthly_rent,
        guarantee_months=guarantee_months,
        guarantee_amount=standard_guarantee_amount,
        reference_months=reference_months,
        first_month_rent_required=first_month_rent_required,
        other_fees=other_fees,
        currency=currency,
    )

    split = calculate_commission_split(
        monthly_rent=monthly_rent,
        reference_months=reference_months,
        client_savings_pct=client_savings_pct,
        owner_incentive_pct=owner_incentive_pct,
        nyuma_revenue_pct=nyuma_revenue_pct,
    )

    if nyuma_participates and reduced_guarantee_amount is not None:
        nyuma = calculate_nyuma_cost(
            monthly_rent=monthly_rent,
            reduced_guarantee=reduced_guarantee_amount,
            reference_months=reference_months,
            split=split,
            first_month_rent_required=first_month_rent_required,
            other_fees=other_fees,
            currency=currency,
        )
        savings_from_guarantee = q(standard.guarantee_amount - nyuma.guarantee_amount)
        total_savings = q(savings_from_guarantee + split.client_savings_amount)
    else:
        # Not participating — Nyuma cost equals standard cost
        nyuma = standard
        total_savings = ZERO

    return NyumaCalculation(
        standard=standard,
        nyuma=nyuma,
        commission_split=split,
        client_total_savings=total_savings,
    )