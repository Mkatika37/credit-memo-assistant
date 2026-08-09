import json
from typing import Any, Dict
from langchain_core.messages import SystemMessage, HumanMessage
from app.metrics import compute_ltv, compute_dti, compute_risk_score, assign_tier
from app.observability import record_llm_call
from app.rag import retrieve_policy
from app.llm import draft_memo_async, get_llm
import app.tools as tools

# Phase 10.3 — evidence-gathering thresholds. Same LTV/DTI breakpoints the
# risk-score weighting uses (metrics.py), so "borderline" here means the same
# thing it means everywhere else in the system.
LTV_TIER_BOUNDARIES = [80.0, 90.0, 95.0]
DTI_TIER_BOUNDARIES = [36.0, 43.0, 50.0]
EVIDENCE_MARGIN = 3.0
DISCREPANCY_THRESHOLD_PCT = 5.0  # verified/appraised more than this % below stated counts as a discrepancy
CONFIDENCE_PENALTY_PER_DISCREPANCY = 0.3

_DOC_FETCHERS = {
    "income_verification": tools.get_income_verification,
    "appraisal": tools.get_appraisal,
    "credit_summary": tools.get_credit_summary,
    "bank_summary": tools.get_bank_summary,
}


def _is_borderline_or_high(value, boundaries, margin=EVIDENCE_MARGIN):
    if value is None:
        return False
    if value >= boundaries[-1]:
        return True
    return any(abs(value - b) <= margin for b in boundaries)


def _fallback_document_selection(reasons):
    """Deterministic mapping used only if the LLM call/parse fails."""
    docs = []
    if "ltv_borderline_or_high" in reasons:
        docs.append("appraisal")
    if "dti_borderline_or_high" in reasons:
        docs.extend(["income_verification", "bank_summary"])
    return docs


def _fetch_document(doc_type: str, application_id: str):
    fetcher = _DOC_FETCHERS.get(doc_type)
    if fetcher is None:
        return None
    try:
        data = json.loads(fetcher(application_id))
    except json.JSONDecodeError:
        return None
    if "error" in data:
        return None
    return data


def ingest(state: dict) -> dict:
    return {"audit": {"ingested": True}}

def compute_metrics_node(state: dict) -> dict:
    app = state.get("application")
    ltv = compute_ltv(app.loan_amount, app.property_value)
    dti = app.debt_to_income
    return {"metrics": {"ltv": ltv, "dti": dti}}

def retrieve_policy_node(state: dict) -> dict:
    policies = []
    provenance = []
    p1 = retrieve_policy("LTV Loan to Value limits", k=1)
    p2 = retrieve_policy("DTI Debt to Income limits", k=1)
    p3 = retrieve_policy("Interest rate risk band", k=1)
    p4 = retrieve_policy("Risk tiers and escalation", k=1)

    found_ids = set()
    for res in p1 + p2 + p3 + p4:
        if res['id'] not in found_ids:
            policies.append(f"[{res['id']}] {res['text']}")
            # Phase 14 Part 7: which exact chunk version grounded this memo
            # -- carried through review_gate_node into audit['policy_provenance'].
            provenance.append({"id": res['id'], "chunk_hash": res.get('chunk_hash')})
            found_ids.add(res['id'])

    return {"policy": policies, "policy_provenance": provenance}

def assess_risk_node(state: dict) -> dict:
    app = state.get("application")
    metrics = state.get("metrics")
    
    ltv = metrics.get('ltv') if metrics else None
    dti = metrics.get('dti') if metrics else None
    rate = app.interest_rate
    
    score = compute_risk_score(ltv, dti, rate)
    tier = assign_tier(score)
    
    return {"risk_score": score, "risk_tier": tier}

def triage_node(state: dict) -> dict:
    app = state.get("application")
    missing_fields = list(state.get("missing_fields", []))
    notes = list(state.get("investigation_notes", []))
    
    needs_investigation = False
    
    if not app.property_value:
        if "property_value" not in missing_fields: missing_fields.append("property_value")
        needs_investigation = True
    if not app.income:
        if "income" not in missing_fields: missing_fields.append("income")
        needs_investigation = True
    if not app.interest_rate:
        if "interest_rate" not in missing_fields: missing_fields.append("interest_rate")
        needs_investigation = True
    if not app.debt_to_income:
        if "debt_to_income" not in missing_fields: missing_fields.append("debt_to_income")
        needs_investigation = True
        
    score = state.get("risk_score")
    if score is not None:
        boundaries = [0.30, 0.60, 0.80]
        for b in boundaries:
            if abs(score - b) <= 0.05:
                needs_investigation = True
                note = f"Score {score} is borderline to {b}"
                if note not in notes:
                    notes.append(note)
                break

    # Hard cap: never route back into investigate more than 2 times. If the
    # issue is still unresolved after 2 passes, stop looping and proceed to
    # draft_memo with a clear note instead of spinning.
    loop_count = state.get("loop_count", 0)
    if needs_investigation and loop_count >= 2:
        needs_investigation = False
        cap_note = (
            "Investigation loop cap reached (2/2); proceeding with available "
            "data. Case remains unresolved and should be treated accordingly."
        )
        if cap_note not in notes:
            notes.append(cap_note)

    # Phase 10.3: independent of the composite-score check above, flag
    # borderline/high LTV or DTI specifically -- these are what decide which
    # evidence documents this case needs, not just whether to investigate.
    metrics = state.get("metrics") or {}
    ltv = metrics.get("ltv")
    dti = metrics.get("dti")
    evidence_reasons = []
    if _is_borderline_or_high(ltv, LTV_TIER_BOUNDARIES):
        evidence_reasons.append("ltv_borderline_or_high")
    if _is_borderline_or_high(dti, DTI_TIER_BOUNDARIES):
        evidence_reasons.append("dti_borderline_or_high")
    needs_evidence = bool(evidence_reasons) and not state.get("evidence_gathered")

    return {
        "needs_investigation": needs_investigation,
        "missing_fields": missing_fields,
        "investigation_notes": notes,
        "needs_evidence": needs_evidence,
        "evidence_reasons": evidence_reasons,
    }

async def investigate_node(state: dict) -> dict:
    """
    Agentic investigation: uses the LLM to reason about missing fields or
    borderline risk scores and appends structured notes that will surface in
    the final memo. Loops back to compute_metrics/assess_risk/triage for
    re-evaluation (bounded by triage's loop cap of 2) rather than deciding
    the route itself.

    Phase 14 Part 8: async (ainvoke) -- the deterministic nodes around this
    one stay plain sync functions; LangGraph runs a mix of sync and async
    nodes fine under ainvoke(), so only the nodes that actually wait on an
    LLM call need to be async.
    """
    app = state.get("application")
    metrics = state.get("metrics", {})
    missing_fields = state.get("missing_fields", [])
    notes = list(state.get("investigation_notes", []))
    score = state.get("risk_score")
    tier = state.get("risk_tier")
    loop_count = state.get("loop_count", 0)

    llm = get_llm()

    # Build context for the LLM
    context = {
        "loan_amount": app.loan_amount,
        "property_value": app.property_value,
        "income": app.income,
        "interest_rate": app.interest_rate,
        "debt_to_income": app.debt_to_income,
        "ltv": metrics.get("ltv"),
        "dti": metrics.get("dti"),
        "risk_score": score,
        "risk_tier": tier,
        "missing_fields": missing_fields,
        "prior_notes": notes,
    }

    system = (
        "You are a credit risk analyst assistant. "
        "Given the loan application context below, produce a short investigative analysis. "
        "If there are missing fields, state what data would be needed and what conservative "
        "assumptions an underwriter might apply. "
        "If the risk score is borderline (close to a tier boundary), reason about which "
        "compensating factors or adverse factors push it clearly into one tier. "
        "Return a JSON object with a single key 'findings' whose value is a list of "
        "short, factual bullet strings (no markdown, no preamble). "
        "Each bullet must NOT introduce any numbers not already in the context."
    )

    human = f"Context:\n{json.dumps(context, indent=2)}"

    llm_calls = list(state.get("llm_usage", []))
    try:
        response = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=human)])
        llm_calls.append(record_llm_call("investigate", response))
        raw = response.content.strip()
        # Try to parse JSON; fall back to treating the whole response as one note
        try:
            parsed = json.loads(raw)
            findings = parsed.get("findings", [raw])
        except json.JSONDecodeError:
            findings = [raw]
    except Exception as exc:
        findings = [f"Investigation LLM error: {exc}"]

    notes.extend(findings)

    # Re-assessment happens back at triage (after compute_metrics/assess_risk
    # re-run); this node only records what it found and bumps the counter.
    return {
        "investigation_notes": notes,
        "loop_count": loop_count + 1,
        "llm_usage": llm_calls,
    }

async def gather_evidence_node(state: dict) -> dict:
    """
    Phase 10.3: reached when triage flags borderline/high LTV or DTI. The
    agent (LLM) decides which supporting documents THIS case needs and why;
    retrieval, the stated-vs-verified comparison, and every recompute are
    plain Python -- the LLM never touches a number.

    Phase 14 Part 8: async (ainvoke) for the same reason as investigate_node.
    """
    app = state.get("application")
    metrics = state.get("metrics") or {}
    reasons = state.get("evidence_reasons", [])
    ltv = metrics.get("ltv")
    dti = metrics.get("dti")

    if not app or not app.application_id:
        return {
            "evidence_gathered": ["No application_id on this case; evidence retrieval skipped."],
            "discrepancies": [],
            "evidence_confidence": 1.0,
        }

    context = {
        "application_id": app.application_id,
        "ltv": ltv,
        "dti": dti,
        "triage_reasons": reasons,
        "available_documents": {
            "income_verification": "Verifies stated annual income against employer/payroll records.",
            "appraisal": "Verifies stated property value against an independent appraisal.",
            "credit_summary": "Credit bureau report: score, monthly debt payments, delinquencies.",
            "bank_summary": "Bank statement summary: average deposits and balance.",
        },
    }

    system = (
        "You are a credit underwriting assistant deciding which supporting documents "
        "to request for THIS specific case, based on what triage flagged. "
        "Guidance: a borderline-or-high LTV calls for the appraisal document. "
        "A borderline-or-high DTI calls for income_verification and bank_summary. "
        "Only request documents relevant to the flagged reasons -- do not request "
        "documents this case does not need. "
        "Return a JSON object with a single key 'documents': a list drawn only from "
        "['income_verification', 'appraisal', 'credit_summary', 'bank_summary']. "
        "No preamble, no markdown."
    )
    human = f"Case:\n{json.dumps(context, indent=2)}"

    # What this case's flagged reasons actually justify. The LLM picks within
    # this set (or a subset of it) rather than roaming freely -- it decides
    # WHICH of the case-relevant documents to pull, not whether to go fetch
    # something unrelated to what triage flagged.
    allowed = set(_fallback_document_selection(reasons))

    llm_calls = list(state.get("llm_usage", []))
    try:
        llm = get_llm()
        response = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=human)])
        llm_calls.append(record_llm_call("gather_evidence", response))
        parsed = json.loads(response.content.strip())
        requested = [d for d in parsed.get("documents", []) if d in allowed]
    except Exception:
        requested = []

    if not requested:
        requested = _fallback_document_selection(reasons)

    fetched: Dict[str, Any] = {}
    evidence_gathered = []
    for doc_type in requested:
        data = _fetch_document(doc_type, app.application_id)
        if data is None:
            evidence_gathered.append(f"{doc_type}: unavailable for {app.application_id}")
            continue
        fetched[doc_type] = data
        reason = "ltv_borderline_or_high" if doc_type == "appraisal" else "dti_borderline_or_high"
        evidence_gathered.append(f"{doc_type} (reason: {reason})")

    discrepancies = []

    if "income_verification" in fetched:
        doc = fetched["income_verification"]
        stated = doc.get("stated_annual_income")
        verified = doc.get("verified_annual_income")
        if stated and verified is not None:
            delta_pct = round((stated - verified) / stated * 100.0, 2)
            if delta_pct > DISCREPANCY_THRESHOLD_PCT:
                verified_monthly = doc.get("verified_monthly_income") or round(verified / 12.0, 2)
                recomputed_dti = None
                if app.debt_to_income is not None and app.income:
                    stated_monthly_debt = (app.debt_to_income / 100.0) * (app.income / 12.0)
                    recomputed_dti = compute_dti(stated_monthly_debt, verified_monthly)
                discrepancies.append({
                    "field": "income",
                    "document": "income_verification",
                    "stated": stated,
                    "verified": verified,
                    "delta_pct": delta_pct,
                    "recomputed_metric": "dti",
                    "original_metric_value": dti,
                    "recomputed_metric_value": recomputed_dti,
                })

    if "appraisal" in fetched:
        doc = fetched["appraisal"]
        stated = doc.get("stated_property_value")
        appraised = doc.get("appraised_value")
        if stated and appraised is not None:
            delta_pct = round((stated - appraised) / stated * 100.0, 2)
            if delta_pct > DISCREPANCY_THRESHOLD_PCT:
                recomputed_ltv = compute_ltv(app.loan_amount, appraised)
                discrepancies.append({
                    "field": "property_value",
                    "document": "appraisal",
                    "stated": stated,
                    "verified": appraised,
                    "delta_pct": delta_pct,
                    "recomputed_metric": "ltv",
                    "original_metric_value": ltv,
                    "recomputed_metric_value": recomputed_ltv,
                })

    # If a discrepancy turned up, also pull credit_summary for fuller
    # context -- a fixed rule, not a fresh LLM judgment call.
    if discrepancies and "credit_summary" not in fetched:
        data = _fetch_document("credit_summary", app.application_id)
        if data is not None:
            fetched["credit_summary"] = data
            evidence_gathered.append("credit_summary (reason: discrepancy found, pulled for fuller context)")

    evidence_confidence = round(max(0.0, 1.0 - CONFIDENCE_PENALTY_PER_DISCREPANCY * len(discrepancies)), 2)

    return {
        "evidence_gathered": evidence_gathered,
        "discrepancies": discrepancies,
        "evidence_confidence": evidence_confidence,
        "llm_usage": llm_calls,
    }


def _build_memo_facts(state: dict) -> dict:
    """
    Phase 13 Part C optimization: send the LLM only what the memo needs to
    narrate, not a raw pass-through of the application object. Drops
    application_id (a case identifier, not memo content) and the raw HMDA
    action_taken code (an uninterpreted regulatory field the LLM has no
    real basis to explain -- passing it through used to produce lines like
    "Action Taken: 1 (approval action)", the model guessing at a code it
    was never given the meaning of). Investigation/evidence/discrepancy
    keys are included only when non-empty, since most applications need
    none of them -- the old version always sent `[]` placeholders for all
    four on every request.
    """
    app = state.get("application")
    metrics = state.get("metrics") or {}

    facts: Dict[str, Any] = {
        "loan_amount": app.loan_amount if app else None,
        "property_value": app.property_value if app else None,
        "income": app.income if app else None,
        "interest_rate": app.interest_rate if app else None,
        "loan_term": app.loan_term if app else None,
        "debt_to_income": app.debt_to_income if app else None,
        "ltv": metrics.get("ltv"),
        "dti": metrics.get("dti"),
        "risk_score": state.get("risk_score"),
        "risk_tier": state.get("risk_tier"),
        "policies": state.get("policy") or [],
    }

    notes = state.get("investigation_notes")
    if notes:
        facts["investigation_notes"] = notes
    missing = state.get("missing_fields")
    if missing:
        facts["missing_fields"] = missing
    evidence = state.get("evidence_gathered")
    if evidence:
        facts["evidence_gathered"] = evidence
    discrepancies = state.get("discrepancies")
    if discrepancies:
        facts["discrepancies"] = discrepancies
        facts["evidence_confidence"] = state.get("evidence_confidence")

    return facts


async def draft_memo_node(state: dict) -> dict:
    """Phase 14 Part 8: async (ainvoke) for the same reason as investigate_node."""
    facts = _build_memo_facts(state)
    memo, response = await draft_memo_async(facts)

    llm_calls = list(state.get("llm_usage", []))
    llm_calls.append(record_llm_call("draft_memo", response))
    return {"memo": memo, "llm_usage": llm_calls}

def review_gate_node(state: dict) -> dict:
    tier = state.get("risk_tier")
    evidence_confidence = state.get("evidence_confidence", 1.0)
    # PROJECT_SPEC.md non-negotiable #3: low confidence, like high risk, goes
    # to human review rather than being presented as final.
    needs_review = tier in ["HIGH", "CRITICAL"] or evidence_confidence < 0.7

    audit = state.get("audit", {})
    audit['metrics'] = state.get("metrics")
    audit['risk_tier'] = tier
    audit['needs_review'] = needs_review
    audit['policies'] = state.get("policy")
    audit['policy_provenance'] = state.get("policy_provenance")
    audit['needs_investigation'] = state.get("needs_investigation")
    audit['evidence_gathered'] = state.get("evidence_gathered")
    audit['discrepancies'] = state.get("discrepancies")
    audit['evidence_confidence'] = evidence_confidence

    return {"needs_review": needs_review, "audit": audit}
