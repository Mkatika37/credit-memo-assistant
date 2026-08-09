import json
import logging
import os
import secrets
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict
from typing import Any, Dict, List, Optional
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.models import LoanApplication
from app.agent import app_graph
from app.db import (
    init_db, save_memo, get_memo, list_memos, get_portfolio,
    save_request_metrics, list_request_metrics,
)
from app.guardrails import validate_input, validate_output, validate_policy_impact_input
from app.llm import IMPACT_REPORT_DISCLAIMER
from app.observability import percentile
from app.policy import DEFAULT_POLICY, NAMED_THRESHOLDS
from app.policy_impact import run_policy_impact, run_policy_impact_from_changes

# Phase 14 Part 4: a real internal error must be logged somewhere useful
# (with a traceback, server-side) instead of only ever being visible to
# whoever happens to be looking at the client's response -- see
# generate_memo's except block below for why that response itself stays
# generic.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("credit_memo.main")

app = FastAPI(
    title="AI Credit Memo Assistant",
    description="Agentic credit memo generation powered by LangGraph + OpenAI.",
    version="1.0.0",
)

init_db()

# Phase 14 Part 2 -- rate limiting. Per-IP, in-memory (single-process; a real
# multi-instance deployment would need a shared backend like Redis, see
# storage_uri). LLM-backed endpoints (POST /memo, POST /policy-impact) get
# their own tighter @limiter.limit(...) below -- each call costs real money
# and takes several seconds -- everything else falls back to default_limits.
# An explicit route decorator replaces the default for that route rather
# than stacking with it (slowapi's override_defaults=True, the default).
limiter = Limiter(key_func=get_remote_address, default_limits=["60/minute"])
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# Phase 14 Part 3 -- simple API-key auth, protecting the same two LLM-backed
# endpoints as the guardrails (Part 1) and the tight rate limit (Part 2):
# each call there costs real money, so each needs a real key, not just an
# open connection. The key comes from the API_KEY env var (never hardcoded,
# same convention as the LLM provider keys in app/llm.py) and is checked
# with a constant-time comparison so response timing can't leak how much of
# a guess was correct. Read-only/deterministic endpoints (GET /portfolio,
# GET /metrics, etc.) are intentionally left open -- only the two LLM
# endpoints are in scope per PHASE14_HARDENING.md Part 3.
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(provided_key: Optional[str] = Depends(_api_key_header)) -> None:
    expected_key = os.getenv("API_KEY")
    if not expected_key:
        # Fail closed: an unconfigured server should reject every request to
        # a protected endpoint, not silently run unauthenticated.
        raise HTTPException(status_code=401, detail="API key auth is not configured on this server.")
    if not provided_key or not secrets.compare_digest(provided_key, expected_key):
        raise HTTPException(status_code=401, detail="Missing or invalid API key.")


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


class ObservabilitySummary(BaseModel):
    total_ms: float
    stage_ms: Dict[str, List[float]]
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float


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
    observability: ObservabilitySummary


class StageLatency(BaseModel):
    p50_ms: float
    p95_ms: float
    samples: int


class MetricsSummaryResponse(BaseModel):
    requests_observed: int
    total_latency_p50_ms: float
    total_latency_p95_ms: float
    avg_tokens_per_request: float
    avg_cost_usd_per_request: float
    stage_latency: Dict[str, StageLatency]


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
    policy_provenance: List[Dict[str, Any]] = []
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
    # extra="allow" for the same reason as MemoRequest -- so the input
    # guardrail can see (and reject) a protected-characteristic field a
    # client sends outside this schema, instead of Pydantic dropping it.
    model_config = ConfigDict(extra="allow")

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
        "policy_provenance": [],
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
        "stage_timings": {},
        "llm_usage": [],
    }


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #

@app.get("/", tags=["Health"])
def health_check():
    """Quick liveness check."""
    return {"status": "ok", "service": "credit-memo-assistant"}


@app.post("/memo", response_model=MemoResponse, tags=["Memo"], dependencies=[Depends(require_api_key)])
@limiter.limit("10/minute")
async def generate_memo(request: Request, payload: MemoRequest):
    """
    Run the full LangGraph pipeline for a single loan application and return
    the drafted credit memo plus all audit metadata.

    Phase 14 Part 8: async -- the graph's LLM-calling nodes (investigate,
    gather_evidence, draft_memo) use ainvoke() internally, so this route
    genuinely releases the event loop while waiting on the LLM provider
    instead of occupying a threadpool worker for the whole 3-11+ second
    call. This changes throughput under concurrent requests, not the
    latency of any single request -- one request still waits the same real
    wall-clock time for the LLM to respond either way. Guardrail checks
    (validate_input/validate_output) and the SQLite writes below stay
    plain sync calls: they're pure CPU/regex work or sub-millisecond local
    disk I/O, not worth the complexity of an async rewrite for what the
    observability data shows costs microseconds against the LLM's seconds.
    """
    request_id = str(uuid.uuid4())
    t0 = time.perf_counter()
    stage_timings: Dict[str, List[float]] = {}

    def _time_stage(name: str, fn, *args):
        t_stage = time.perf_counter()
        out = fn(*args)
        stage_timings.setdefault(name, []).append(round((time.perf_counter() - t_stage) * 1000, 2))
        return out

    input_check = _time_stage("guardrail_input", validate_input, payload.model_dump())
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
        result = await app_graph.ainvoke(_build_initial_state(loan))
    except Exception:
        # Phase 14 Part 4: log the real error (with traceback) server-side;
        # never return str(exc) to the client -- it could be a provider
        # error, a stray file path, or anything else internal. request_id
        # is safe to return and lets this specific failure be found in logs.
        logger.exception("Unhandled error generating memo (request_id=%s)", request_id)
        raise HTTPException(
            status_code=500,
            detail=f"An internal error occurred while generating the memo. Reference ID: {request_id}",
        )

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
    output_check = _time_stage("guardrail_output", validate_output, result.get("memo", "") or "", output_facts)
    if not output_check.passed:
        raise HTTPException(status_code=500, detail={
            "guardrail": "output", "violations": output_check.violations,
        })
    result["memo"] = output_check.repaired_text

    # Merge the graph's own per-node timings (app.observability.instrument_node)
    # with the guardrail timings measured here.
    all_stage_timings: Dict[str, List[float]] = {**result.get("stage_timings", {})}
    for stage, samples in stage_timings.items():
        all_stage_timings.setdefault(stage, []).extend(samples)

    llm_usage = result.get("llm_usage", [])
    prompt_tokens = sum(c.get("prompt_tokens", 0) for c in llm_usage)
    completion_tokens = sum(c.get("completion_tokens", 0) for c in llm_usage)
    total_tokens = sum(c.get("total_tokens", 0) for c in llm_usage)
    estimated_cost_usd = round(sum(c.get("estimated_cost_usd", 0.0) for c in llm_usage), 6)

    save_request_metrics({
        "request_id": request_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "endpoint": "/memo",
        "total_ms": duration_ms,
        "stage_ms": json.dumps(all_stage_timings),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "estimated_cost_usd": estimated_cost_usd,
        "llm_calls": len(llm_usage),
    })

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
        "policy_provenance": json.dumps(result.get("policy_provenance", [])),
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
        observability=ObservabilitySummary(
            total_ms=duration_ms,
            stage_ms=all_stage_timings,
            llm_calls=len(llm_usage),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=estimated_cost_usd,
        ),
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


@app.get("/metrics", response_model=MetricsSummaryResponse, tags=["Observability"])
def get_metrics_summary(limit: int = 200):
    """
    Phase 13 Part C: aggregates the last `limit` /memo requests (request_metrics
    table, populated by generate_memo) into per-stage p50/p95 latency, average
    tokens/request, and average estimated cost/request. Real numbers from real
    requests -- no synthetic benchmark data.
    """
    rows = list_request_metrics(limit=limit)
    if not rows:
        return MetricsSummaryResponse(
            requests_observed=0, total_latency_p50_ms=0.0, total_latency_p95_ms=0.0,
            avg_tokens_per_request=0.0, avg_cost_usd_per_request=0.0, stage_latency={},
        )

    total_latencies = [r["total_ms"] for r in rows if r["total_ms"] is not None]
    tokens = [r["total_tokens"] or 0 for r in rows]
    costs = [r["estimated_cost_usd"] or 0.0 for r in rows]

    stage_samples: Dict[str, List[float]] = {}
    for r in rows:
        stage_ms = json.loads(r["stage_ms"]) if r.get("stage_ms") else {}
        for stage, durations in stage_ms.items():
            stage_samples.setdefault(stage, []).extend(durations)

    stage_latency = {
        stage: StageLatency(
            p50_ms=percentile(durations, 50),
            p95_ms=percentile(durations, 95),
            samples=len(durations),
        )
        for stage, durations in stage_samples.items()
    }

    return MetricsSummaryResponse(
        requests_observed=len(rows),
        total_latency_p50_ms=percentile(total_latencies, 50),
        total_latency_p95_ms=percentile(total_latencies, 95),
        avg_tokens_per_request=round(sum(tokens) / len(tokens), 1),
        avg_cost_usd_per_request=round(sum(costs) / len(costs), 6),
        stage_latency=stage_latency,
    )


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


@app.post("/policy-impact", response_model=PolicyImpactResponse, tags=["Policy Impact"], dependencies=[Depends(require_api_key)])
@limiter.limit("10/minute")
async def post_policy_impact(request: Request, payload: PolicyImpactRequest):
    """
    Phase 11 Part B: re-score the current portfolio under a changed policy
    and draft an impact report. Pass EITHER `instruction` (plain English --
    the LLM maps it to a threshold, then Python re-scores deterministically)
    OR `changes` directly (a {named_threshold: value} dict, e.g. from UI
    sliders that already know the exact number -- no LLM parsing needed).
    This simulates only; no loan's stored tier or status is changed.

    Phase 14 Part 8: async, same rationale as POST /memo -- both LLM calls
    this can make (parse_policy_change, draft_impact_report_async) release
    the event loop while waiting on the provider instead of blocking a
    worker thread for it.
    """
    input_check = validate_policy_impact_input(payload.model_dump())
    if not input_check.passed:
        raise HTTPException(status_code=400, detail={
            "guardrail": "input", "violations": input_check.violations,
        })

    if payload.changes:
        try:
            outcome = await run_policy_impact_from_changes(payload.changes, instruction=payload.instruction)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    elif payload.instruction:
        outcome = await run_policy_impact(payload.instruction)
    else:
        raise HTTPException(status_code=400, detail="Provide either 'instruction' or 'changes'.")

    output_facts = {
        "instruction": outcome.get("instruction"),
        "policy_change": outcome.get("policy_change"),
        "summary": outcome.get("summary"),
    }
    output_check = validate_output(
        outcome.get("report", "") or "", output_facts, disclaimer=IMPACT_REPORT_DISCLAIMER,
    )
    if not output_check.passed:
        raise HTTPException(status_code=500, detail={
            "guardrail": "output", "violations": output_check.violations,
        })
    outcome["report"] = output_check.repaired_text

    return PolicyImpactResponse(**outcome)
