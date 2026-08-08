from pydantic import BaseModel
from typing import Optional, List, Dict, Any

class LoanApplication(BaseModel):
    application_id: Optional[str] = None
    loan_amount: float
    property_value: Optional[float] = None
    income: Optional[float] = None
    interest_rate: Optional[float] = None
    loan_term: Optional[float] = None
    debt_to_income: Optional[float] = None
    action_taken: Optional[str] = None

class CreditMetrics(BaseModel):
    ltv: Optional[float] = None
    dti: Optional[float] = None

class MemoResult(BaseModel):
    memo: str
    risk_tier: str
    needs_review: bool
    cited_policies: List[str] = []

class CreditState(BaseModel):
    application: LoanApplication
    metrics: Optional[CreditMetrics] = None
    policy: List[str] = []
    risk_score: Optional[float] = None
    risk_tier: Optional[str] = None
    needs_review: bool = False
    memo: Optional[str] = None
    audit: Dict[str, Any] = {}
    
    # Phase 6.5 fields
    needs_investigation: bool = False
    missing_fields: List[str] = []
    investigation_notes: List[str] = []
    loop_count: int = 0

    # Phase 10.3 fields
    needs_evidence: bool = False
    evidence_reasons: List[str] = []
    evidence_gathered: List[str] = []
    discrepancies: List[Dict[str, Any]] = []
    evidence_confidence: float = 1.0
