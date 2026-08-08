from typing import Optional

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


def compute_risk_score(ltv: Optional[float], dti: Optional[float], interest_rate: Optional[float]) -> float:
    """
    Compute a combined 0-1 risk score based on LTV, DTI, and interest rate weights.
    LEND-001, LEND-002, LEND-003
    """
    # LTV Weight
    if ltv is None:
        ltv_weight = 1.0  # Max risk if missing
    elif ltv <= 80:
        ltv_weight = 0.2
    elif ltv <= 90:
        ltv_weight = 0.5
    elif ltv <= 95:
        ltv_weight = 0.8
    else:
        ltv_weight = 1.0
        
    # DTI Weight
    if dti is None:
        dti_weight = 1.0  # Max risk if missing
    elif dti <= 36:
        dti_weight = 0.2
    elif dti <= 43:
        dti_weight = 0.5
    elif dti <= 50:
        dti_weight = 0.8
    else:
        dti_weight = 1.0
        
    # Interest Rate Weight
    if interest_rate is None:
        rate_weight = 1.0 # Max risk if missing
    elif interest_rate < 4.0:
        rate_weight = 0.2
    elif interest_rate < 6.0:
        rate_weight = 0.5
    elif interest_rate < 8.0:
        rate_weight = 0.8
    else:
        rate_weight = 1.0
        
    # Combine into a 0-1 score
    return (ltv_weight + dti_weight + rate_weight) / 3.0


def assign_tier(risk_score: float) -> str:
    """
    Assign a risk tier based on the composite score.
    LEND-004
    """
    if risk_score < 0.30:
        return "LOW"
    elif risk_score < 0.60:
        return "MEDIUM"
    elif risk_score < 0.80:
        return "HIGH"
    else:
        return "CRITICAL"
