import json
import time
import uuid
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Any, Dict, List, Optional

from app.models import LoanApplication
from app.agent import app_graph
from app.db import init_db, save_memo, get_memo, list_memos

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
