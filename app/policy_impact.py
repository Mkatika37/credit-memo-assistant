"""
Phase 11 Part B (PHASE11_POLICY_IMPACT.md) — the policy-diff engine.

    load current portfolio -> for each loan, re-run the DETERMINISTIC scoring
    under the NEW policy -> compare old tier vs new tier -> identify
    NEWLY-FLAGGED loans -> summarize the impact -> draft an impact report

This is a plain linear pipeline (parse -> simulate -> summarize -> report),
not a LangGraph: there's no branching or looping to justify one, unlike the
credit-memo graph's investigate/gather_evidence loops.

The only place an LLM touches this feature is parse_policy_change (translating
English into a {threshold_name: value} dict using the user's own numbers) and
draft_impact_report (narrating already-computed facts). Every score, tier
comparison, and aggregate figure is app/metrics.py run through app/policy.py's
validated thresholds -- reproducible, and never decided by the LLM.
"""

import json
from collections import Counter
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from app.db import get_portfolio
from app.llm import draft_impact_report_async, get_llm
from app.metrics import assign_tier, compute_risk_score
from app.policy import DEFAULT_POLICY, NAMED_THRESHOLDS, apply_named_changes

TIER_ORDER = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}

_METRIC_BY_BOUNDARY_ARRAY = {
    "ltv_boundaries": "ltv",
    "dti_boundaries": "dti",
    "rate_boundaries": "interest_rate",
    "tier_boundaries": "old_risk_score",
}


def simulate_policy_change(changes: Dict[str, float]) -> List[Dict[str, Any]]:
    """
    Deterministically re-score the entire portfolio under a changed policy.

    `changes`: {named_threshold: new_value} (see app.policy.NAMED_THRESHOLDS).
    Returns the before/after per loan. Pure Python: app/metrics.py run once
    per loan under the new thresholds, compared against the tier already
    stored in the portfolio table (the "old"/current-policy result).
    """
    policy = apply_named_changes(changes)
    portfolio = get_portfolio()

    results = []
    for loan in portfolio:
        new_score = compute_risk_score(
            loan["ltv"], loan["dti"], loan["interest_rate"],
            ltv_boundaries=policy["ltv_boundaries"],
            dti_boundaries=policy["dti_boundaries"],
            rate_boundaries=policy["rate_boundaries"],
        )
        new_tier = assign_tier(new_score, tier_boundaries=policy["tier_boundaries"])
        old_tier = loan["tier"]

        results.append({
            "application_id": loan["application_id"],
            "ltv": loan["ltv"],
            "dti": loan["dti"],
            "interest_rate": loan["interest_rate"],
            "loan_amount": loan["loan_amount"],
            "old_risk_score": loan["risk_score"],
            "new_risk_score": round(new_score, 4),
            "old_tier": old_tier,
            "new_tier": new_tier,
            "tier_changed": new_tier != old_tier,
            "newly_flagged": TIER_ORDER[new_tier] > TIER_ORDER[old_tier],
        })
    return results


def _driving_segments(changes: Dict[str, float], results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    For each threshold that actually moved, the band between its old and new
    value is structurally the only place weights could change -- report how
    many loans sit in that band and how many of those were newly flagged.
    Deterministic: no LLM judgment about "what's driving it".
    """
    segments = []
    for name, new_value in changes.items():
        array_key, idx = NAMED_THRESHOLDS[name]
        old_value = DEFAULT_POLICY[array_key][idx]
        if old_value == new_value:
            continue

        lo, hi = sorted([old_value, float(new_value)])
        metric_key = _METRIC_BY_BOUNDARY_ARRAY[array_key]
        in_band = [r for r in results if r.get(metric_key) is not None and lo < r[metric_key] <= hi]
        newly_flagged_in_band = [r for r in in_band if r["newly_flagged"]]

        segments.append({
            "threshold": name,
            "metric": metric_key,
            "old_value": old_value,
            "new_value": float(new_value),
            "band": [lo, hi],
            "loans_in_band": len(in_band),
            "newly_flagged_in_band": len(newly_flagged_in_band),
        })
    return segments


def summarize_impact(results: List[Dict[str, Any]], changes: Dict[str, float]) -> Dict[str, Any]:
    """Deterministic aggregation over simulate_policy_change's output."""
    changed = [r for r in results if r["tier_changed"]]
    newly_flagged = [r for r in results if r["newly_flagged"]]
    improved = [r for r in changed if not r["newly_flagged"]]

    transitions = Counter((r["old_tier"], r["new_tier"]) for r in changed)

    return {
        "total_loans": len(results),
        "loans_changing_tier": len(changed),
        "loans_newly_flagged": len(newly_flagged),
        "loans_improved": len(improved),
        "exposure_newly_flagged": round(sum(r["loan_amount"] for r in newly_flagged), 2),
        "tier_transitions": [
            {"from": frm, "to": to, "count": count}
            for (frm, to), count in transitions.most_common()
        ],
        "driving_segments": _driving_segments(changes, results),
    }


async def parse_policy_change(instruction: str) -> Dict[str, float]:
    """
    Translate a plain-English policy-change instruction into a structured
    {named_threshold: new_value} dict. The only number the LLM handles here
    is the one the user already stated in their instruction -- it is not
    estimating, computing, or inventing a threshold, only labeling it.
    app.policy.apply_named_changes re-validates every name afterward.

    Phase 14 Part 8: async (uses ainvoke) -- part of the real request path
    (POST /policy-impact). No sync caller exists outside tests, so this was
    converted in place.
    """
    llm = get_llm()
    allowed = ", ".join(sorted(NAMED_THRESHOLDS))
    system = (
        "You translate a plain-English lending-policy change into a JSON object "
        "of {threshold_name: new_numeric_value}. "
        f"Only these threshold names are valid: {allowed}. "
        "Guidance: 'DTI limit' / 'qualified mortgage DTI limit' means dti_qm_limit "
        "(currently 43%, LEND-002). 'max LTV' / 'high-risk LTV threshold' means "
        "ltv_high_risk_threshold (currently 95%, LEND-001). "
        "Use the EXACT numeric value the user stated -- never estimate, round, or "
        "invent a number they did not give you. "
        "If the instruction does not map to any of the valid threshold names "
        "(for example, a macro-stress offset, which is not a supported parameter), "
        "return an empty JSON object {}. "
        "Return ONLY the JSON object -- no preamble, no markdown."
    )
    response = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=instruction)])
    try:
        parsed = json.loads(response.content.strip())
    except (json.JSONDecodeError, AttributeError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {k: v for k, v in parsed.items() if k in NAMED_THRESHOLDS}


async def run_policy_impact_from_changes(changes: Dict[str, float], instruction: str = None) -> Dict[str, Any]:
    """
    simulate -> summarize -> draft report, given an already-structured
    changes dict (e.g. from UI sliders, no LLM parsing needed). This is what
    run_policy_impact delegates to once it has a changes dict, and what the
    API's POST /policy-impact uses directly when the caller already knows
    the exact thresholds. Simulates only -- no portfolio row or loan status
    is changed by this call.

    Phase 14 Part 8: async -- simulate_policy_change/summarize_impact stay
    plain sync calls (pure Python, no I/O to wait on), only the LLM-drafted
    report needs the event loop released while it waits on the provider.
    """
    results = simulate_policy_change(changes)
    summary = summarize_impact(results, changes)
    report = await draft_impact_report_async({
        "instruction": instruction,
        "policy_change": changes,
        "summary": summary,
    })

    return {
        "instruction": instruction,
        "policy_change": changes,
        "results": results,
        "summary": summary,
        "report": report,
    }


async def run_policy_impact(instruction: str) -> Dict[str, Any]:
    """
    Full pipeline: parse (LLM) -> simulate (Python) -> summarize (Python) ->
    draft report (LLM). This simulates; it does not act -- no portfolio row
    or loan status is changed by this call.
    """
    changes = await parse_policy_change(instruction)
    if not changes:
        return {
            "instruction": instruction,
            "policy_change": {},
            "results": [],
            "summary": None,
            "report": (
                "Could not map this instruction to a supported policy threshold. "
                f"Supported: {', '.join(sorted(NAMED_THRESHOLDS))}. No simulation was run."
            ),
        }

    return await run_policy_impact_from_changes(changes, instruction=instruction)
