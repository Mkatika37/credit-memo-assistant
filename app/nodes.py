import json
from typing import Any, Dict
from langchain_core.messages import SystemMessage, HumanMessage
from app.metrics import compute_ltv, compute_dti, compute_risk_score, assign_tier
from app.rag import retrieve_policy
from app.llm import draft_memo, get_llm

def ingest(state: dict) -> dict:
    return {"audit": {"ingested": True}}

def compute_metrics_node(state: dict) -> dict:
    app = state.get("application")
    ltv = compute_ltv(app.loan_amount, app.property_value)
    dti = app.debt_to_income
    return {"metrics": {"ltv": ltv, "dti": dti}}

def retrieve_policy_node(state: dict) -> dict:
    policies = []
    p1 = retrieve_policy("LTV Loan to Value limits", k=1)
    p2 = retrieve_policy("DTI Debt to Income limits", k=1)
    p3 = retrieve_policy("Interest rate risk band", k=1)
    p4 = retrieve_policy("Risk tiers and escalation", k=1)
    
    found_ids = set()
    for res in p1 + p2 + p3 + p4:
        if res['id'] not in found_ids:
            policies.append(f"[{res['id']}] {res['text']}")
            found_ids.add(res['id'])
            
    return {"policy": policies}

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

    return {
        "needs_investigation": needs_investigation,
        "missing_fields": missing_fields,
        "investigation_notes": notes
    }

def investigate_node(state: dict) -> dict:
    """
    Agentic investigation: uses the LLM to reason about missing fields or
    borderline risk scores and appends structured notes that will surface in
    the final memo. Loops back to compute_metrics/assess_risk/triage for
    re-evaluation (bounded by triage's loop cap of 2) rather than deciding
    the route itself.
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

    try:
        response = llm.invoke([SystemMessage(content=system), HumanMessage(content=human)])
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
    }

def draft_memo_node(state: dict) -> dict:
    facts = {
        "metrics": state.get("metrics"),
        "risk_score": state.get("risk_score"),
        "risk_tier": state.get("risk_tier"),
        "policies": state.get("policy"),
        "investigation_notes": state.get("investigation_notes"),
        "missing_fields": state.get("missing_fields"),
        "application": state.get("application").model_dump() if state.get("application") else None
    }
    
    memo = draft_memo(facts)
    return {"memo": memo}

def review_gate_node(state: dict) -> dict:
    tier = state.get("risk_tier")
    needs_review = tier in ["HIGH", "CRITICAL"]
        
    audit = state.get("audit", {})
    audit['metrics'] = state.get("metrics")
    audit['risk_tier'] = tier
    audit['needs_review'] = needs_review
    audit['policies'] = state.get("policy")
    audit['needs_investigation'] = state.get("needs_investigation")
    
    return {"needs_review": needs_review, "audit": audit}
