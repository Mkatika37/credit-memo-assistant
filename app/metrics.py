from typing import Optional

# LEND-001/002/003/004 default thresholds. Phase 11 Part B's policy-diff
# engine (app/policy.py) re-scores against overridden versions of these same
# boundaries -- these constants are what "the current policy" means.
LTV_BOUNDARIES = [80.0, 90.0, 95.0]
DTI_BOUNDARIES = [36.0, 43.0, 50.0]
RATE_BOUNDARIES = [4.0, 6.0, 8.0]
TIER_BOUNDARIES = [0.30, 0.60, 0.80]

_BAND_WEIGHTS = [0.2, 0.5, 0.8, 1.0]
_TIER_LABELS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]


def compute_ltv(loan_amount: float, property_value: float) -> Optional[float]:
    """
    Compute Loan-to-Value (LTV) ratio.
    LEND-001
    """
    if not property_value or property_value <= 0:
        return None
    return (loan_amount / property_value) * 100.0


def compute_dti(monthly_debt: float, monthly_income: float) -> Optional[float]:
    """
    Compute Debt-to-Income (DTI) ratio.
    LEND-002
    """
    if not monthly_income or monthly_income <= 0:
        return None
    return (monthly_debt / monthly_income) * 100.0


def _band_weight(value: Optional[float], boundaries) -> float:
    """Missing data is treated as max risk, same as before boundaries existed."""
    if value is None:
        return 1.0
    for boundary, weight in zip(boundaries, _BAND_WEIGHTS):
        if value <= boundary:
            return weight
    return _BAND_WEIGHTS[-1]


def compute_risk_score(
    ltv: Optional[float],
    dti: Optional[float],
    interest_rate: Optional[float],
    *,
    ltv_boundaries=LTV_BOUNDARIES,
    dti_boundaries=DTI_BOUNDARIES,
    rate_boundaries=RATE_BOUNDARIES,
) -> float:
    """
    Compute a combined 0-1 risk score based on LTV, DTI, and interest rate weights.
    LEND-001, LEND-002, LEND-003

    The boundary lists default to the current policy (LTV/DTI/RATE_BOUNDARIES
    above) but can be overridden -- this is what lets Phase 11 Part B re-run
    this exact same deterministic math under a changed policy.
    """
    ltv_weight = _band_weight(ltv, ltv_boundaries)
    dti_weight = _band_weight(dti, dti_boundaries)
    rate_weight = _band_weight(interest_rate, rate_boundaries)
    return (ltv_weight + dti_weight + rate_weight) / 3.0


def assign_tier(risk_score: float, *, tier_boundaries=TIER_BOUNDARIES) -> str:
    """
    Assign a risk tier based on the composite score.
    LEND-004
    """
    for boundary, label in zip(tier_boundaries, _TIER_LABELS):
        if risk_score < boundary:
            return label
    return _TIER_LABELS[-1]
