import json
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from typing import Any, Dict, List, Optional

from app.models import LoanApplication
from app.agent import app_graph
from app.db import init_db, save_memo, get_memo, list_memos, get_portfolio
from app.guardrails import validate_input, validate_output
from app.policy import DEFAULT_POLICY, NAMED_THRESHOLDS
from app.policy_impact import run_policy_impact, run_policy_impact_from_changes

app = FastAPI(
    title="AI Credit Memo Assistant",
    description="Agentic credit memo generation powered by LangGraph + OpenAI.",
    version="1.0.0",
)

init_db()


# --------------------------------------------------------------------------- #
# Request / Response schemas
# --------------------------------------------------------------------------- #

class MemoRequest(BaseModel):
    # extra="allow" so the input guardrail can see (and reject) fields
    # outside this schema -- e.g. a client that sends "race" or "gender"
    # alongside the loan fields, which Pydantic would otherwise silently drop.
    model_config = ConfigDict(extra="allow")

    application_id: Optional[str] = None
    loan_amount: float
    property_value: Optional[float] = None
    income: Optional[float] = None
    interest_rate: Optional[float] = None
    loan_term: Optional[float] = 360
    debt_to_income: Optional[float] = None
    action_taken: Optional[str] = "1"


class MemoResponse(BaseModel):
    request_id: str
    risk_tier: str
    risk_score: float
    needs_review: bool
    needs_investigation_triggered: bool
    investigation_notes: List[str]
    evidence_gathered: List[str]
    discrepancies: List[Dict[str, Any]]
    evidence_confidence: float
    memo: str
    audit: Dict[str, Any]
    duration_ms: float


class MemoHistoryItem(BaseModel):
    request_id: str
    created_at: str
    loan_amount: Optional[float] = None
    property_value: Optional[float] = None
    income: Optional[float] = None
    interest_rate: Optional[float] = None
    loan_term: Optional[float] = None
    debt_to_income: Optional[float] = None
    ltv: Optional[float] = None
    dti: Optional[float] = None
    risk_score: Optional[float] = None
    risk_tier: Optional[str] = None
    needs_review: bool
    needs_investigation_triggered: bool
    loop_count: int
    memo: str
    policies: List[str] = []
    investigation_notes: List[str] = []
    evidence_gathered: List[str] = []
    discrepancies: List[Dict[str, Any]] = []
    evidence_confidence: Optional[float] = None
    duration_ms: float


class PortfolioLoan(BaseModel):
    application_id: str
    ltv: Optional[float] = None
    dti: Optional[float] = None
    risk_score: Optional[float] = None
    tier: Optional[str] = None
    current_status: Optional[str] = None
    loan_amount: Optional[float] = None
    interest_rate: Optional[float] = None


class PortfolioSummary(BaseModel):
    total_loans: int
    total_exposure: float
    tier_counts: Dict[str, int]


class PortfolioResponse(BaseModel):
    summary: PortfolioSummary
    loans: List[PortfolioLoan]


class PolicyThresholdsResponse(BaseModel):
    default_policy: Dict[str, List[float]]
    named_thresholds: Dict[str, str]  # name -> "array_key[index]", so the UI knows what each name means


class PolicyImpactRequest(BaseModel):
    instruction: Optional[str] = None
    changes: Optional[Dict[str, float]] = None


class PolicyImpactLoanResult(BaseModel):
    application_id: str
    ltv: Optional[float] = None
    dti: Optional[float] = None
    interest_rate: Optional[float] = None
    loan_amount: Optional[float] = None
    old_risk_score: Optional[float] = None
    new_risk_score: Optional[float] = None
    old_tier: str
    new_tier: str
    tier_changed: bool
    newly_flagged: bool


class PolicyImpactResponse(BaseModel):
    instruction: Optional[str] = None
    policy_change: Dict[str, float]
    results: List[PolicyImpactLoanResult]
    summary: Optional[Dict[str, Any]] = None
    report: str


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _build_initial_state(loan: LoanApplication) -> dict:
    return {
        "application": loan,
        "metrics": None,
        "policy": [],
        "risk_score": None,
        "risk_tier": None,
        "needs_review": False,
        "memo": None,
        "audit": {},
        "needs_investigation": False,
        "missing_fields": [],
        "investigation_notes": [],
        "loop_count": 0,
        "needs_evidence": False,
        "evidence_reasons": [],
        "evidence_gathered": [],
        "discrepancies": [],
        "evidence_confidence": 1.0,
    }


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #

@app.get("/", tags=["Health"])
def health_check():
    """Quick liveness check."""
    return {"status": "ok", "service": "credit-memo-assistant"}


@app.post("/memo", response_model=MemoResponse, tags=["Memo"])
def generate_memo(payload: MemoRequest):
    """
    Run the full LangGraph pipeline for a single loan application and return
    the drafted credit memo plus all audit metadata.
    """
    request_id = str(uuid.uuid4())
    t0 = time.perf_counter()

    input_check = validate_input(payload.model_dump())
    if not input_check.passed:
        raise HTTPException(status_code=400, detail={
            "guardrail": "input", "violations": input_check.violations,
        })

    loan = LoanApplication(
        application_id=payload.application_id,
        loan_amount=payload.loan_amount,
        property_value=payload.property_value,
        income=payload.income,
        interest_rate=payload.interest_rate,
        loan_term=payload.loan_term,
        debt_to_income=payload.debt_to_income,
        action_taken=payload.action_taken,
    )

    try:
        result = app_graph.invoke(_build_initial_state(loan))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    metrics = result.get("metrics") or {}

    output_facts = {
        "application": loan.model_dump(),
        "metrics": metrics,
        "risk_score": result.get("risk_score"),
        "policy": result.get("policy"),
        "investigation_notes": result.get("investigation_notes"),
        "missing_fields": result.get("missing_fields"),
        "evidence_gathered": result.get("evidence_gathered"),
        "discrepancies": result.get("discrepancies"),
        "evidence_confidence": result.get("evidence_confidence"),
    }
    output_check = validate_output(result.get("memo", "") or "", output_facts)
    if not output_check.passed:
        raise HTTPException(status_code=500, detail={
            "guardrail": "output", "violations": output_check.violations,
        })
    result["memo"] = output_check.repaired_text

    save_memo({
        "request_id": request_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "loan_amount": loan.loan_amount,
        "property_value": loan.property_value,
        "income": loan.income,
        "interest_rate": loan.interest_rate,
        "loan_term": loan.loan_term,
        "debt_to_income": loan.debt_to_income,
        "ltv": metrics.get("ltv"),
        "dti": metrics.get("dti"),
        "risk_score": result.get("risk_score"),
        "risk_tier": result.get("risk_tier"),
        "needs_review": int(bool(result.get("needs_review"))),
        "needs_investigation_triggered": int(result.get("loop_count", 0) > 0),
        "loop_count": result.get("loop_count", 0),
        "memo": result.get("memo", ""),
        "policies": json.dumps(result.get("policy", [])),
        "investigation_notes": json.dumps(result.get("investigation_notes", [])),
        "evidence_gathered": json.dumps(result.get("evidence_gathered", [])),
        "discrepancies": json.dumps(result.get("discrepancies", [])),
        "evidence_confidence": result.get("evidence_confidence"),
        "duration_ms": duration_ms,
    })

    return MemoResponse(
        request_id=request_id,
        risk_tier=result.get("risk_tier", "UNKNOWN"),
        risk_score=result.get("risk_score", -1.0),
        needs_review=result.get("needs_review", False),
        needs_investigation_triggered=result.get("loop_count", 0) > 0,
        investigation_notes=result.get("investigation_notes", []),
        evidence_gathered=result.get("evidence_gathered", []),
        discrepancies=result.get("discrepancies", []),
        evidence_confidence=result.get("evidence_confidence", 1.0),
        memo=result.get("memo", ""),
        audit=result.get("audit", {}),
        duration_ms=duration_ms,
    )


@app.get("/memos", response_model=List[MemoHistoryItem], tags=["History"])
def get_memo_history(limit: int = 50, offset: int = 0):
    """
    The audit trail (LEND-007): every drafted memo, most recent first.
    """
    return list_memos(limit=limit, offset=offset)


@app.get("/memos/{request_id}", response_model=MemoHistoryItem, tags=["History"])
def get_memo_history_item(request_id: str):
    """Look up one past memo by its request_id, exactly as it was drafted."""
    record = get_memo(request_id)
    if not record:
        raise HTTPException(status_code=404, detail="Memo not found")
    return record


@app.get("/metrics/{loan_amount}/{property_value}/{dti}/{rate}", tags=["Metrics"])
def quick_metrics(loan_amount: float, property_value: float, dti: float, rate: float):
    """
    Deterministic quick-metrics endpoint — no LLM call, purely math.
    Useful for front-end previews or integration tests.
    """
    from app.metrics import compute_ltv, compute_risk_score, assign_tier
    ltv = compute_ltv(loan_amount, property_value)
    score = compute_risk_score(ltv, dti, rate)
    tier = assign_tier(score)
    return {"ltv": ltv, "dti": dti, "risk_score": score, "risk_tier": tier}


@app.get("/portfolio", response_model=PortfolioResponse, tags=["Portfolio"])
def get_portfolio_view():
    """
    Phase 11.1's scored "current book" (app.db.get_portfolio, populated by
    scripts/build_portfolio.py) plus a deterministic summary -- total loans,
    total dollar exposure, and a count by tier. No LLM, no re-scoring here.
    """
    loans = get_portfolio()
    tier_counts = dict(Counter(loan["tier"] for loan in loans if loan.get("tier")))
    total_exposure = round(sum(loan.get("loan_amount") or 0.0 for loan in loans), 2)

    return PortfolioResponse(
        summary=PortfolioSummary(
            total_loans=len(loans),
            total_exposure=total_exposure,
            tier_counts=tier_counts,
        ),
        loans=loans,
    )


@app.get("/policy-thresholds", response_model=PolicyThresholdsResponse, tags=["Policy Impact"])
def get_policy_thresholds():
    """
    The current (default) policy thresholds and the full whitelist of named
    thresholds a policy change may adjust (app.policy.NAMED_THRESHOLDS) --
    so the UI can build its controls from the real values instead of
    hardcoding a copy of them.
    """
    named = {
        name: f"{array_key}[{idx}]"
        for name, (array_key, idx) in NAMED_THRESHOLDS.items()
    }
    return PolicyThresholdsResponse(default_policy=DEFAULT_POLICY, named_thresholds=named)


@app.post("/policy-impact", response_model=PolicyImpactResponse, tags=["Policy Impact"])
def post_policy_impact(payload: PolicyImpactRequest):
    """
    Phase 11 Part B: re-score the current portfolio under a changed policy
    and draft an impact report. Pass EITHER `instruction` (plain English --
    the LLM maps it to a threshold, then Python re-scores deterministically)
    OR `changes` directly (a {named_threshold: value} dict, e.g. from UI
    sliders that already know the exact number -- no LLM parsing needed).
    This simulates only; no loan's stored tier or status is changed.
    """
    if payload.changes:
        try:
            outcome = run_policy_impact_from_changes(payload.changes, instruction=payload.instruction)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    elif payload.instruction:
        outcome = run_policy_impact(payload.instruction)
    else:
        raise HTTPException(status_code=400, detail="Provide either 'instruction' or 'changes'.")

    return PolicyImpactResponse(**outcome)
