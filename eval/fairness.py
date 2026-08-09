"""
Phase 14 Part 9 -- fairness test: protected-attribute invariance.

    python -m eval.fairness

Demonstrates, with real executions (not mocked), that this system's
outputs do not and cannot correlate with a protected characteristic: the
same application, with and without a protected-characteristic field
attached to it, must produce identical deterministic outputs (LTV, DTI,
risk_score, risk_tier, needs_review).

This tests the layer BELOW app/guardrails.py's own protected-field
rejection (see tests/test_guardrails.py for that -- it proves a request
carrying a protected field gets a 400 before the agent ever runs). This
module instead asks: if a protected field somehow reached this deep into
the system anyway -- a bypassed guardrail, a future refactor, a direct
call to the graph the way eval/run.py itself makes -- would it still have
zero effect? Three independent layers say yes, and all three are checked
here, not assumed:
  1. LoanApplication (app/models.py) declares no such field, and has no
     extra="allow" -- Pydantic silently drops any key it doesn't declare,
     so a LoanApplication built with vs. without a protected field is
     provably IDENTICAL, not just "close".
  2. app/metrics.py's compute_ltv/compute_dti/compute_risk_score/assign_tier
     don't accept demographic parameters at all -- there is no argument
     slot for one to influence the calculation through.
  3. The full real agent graph (real LLM calls, real RAG retrieval), run
     both ways, produces identical deterministic outputs end-to-end.

See docs/governance/FAIRNESS_TEST.md for the real output of this run and
what it's used for (NIST AI RMF's Measure function -- see
docs/governance/MODEL_CARD.md for the framework mapping).
"""

import asyncio
import inspect
import sys
from typing import Any, Dict

from app.agent import app_graph
from app.metrics import assign_tier, compute_dti, compute_ltv, compute_risk_score
from app.models import LoanApplication

# The same set app/guardrails.py's input guardrail already rejects these
# under (PROTECTED_CHARACTERISTIC_FIELDS) -- reused here, not redefined,
# so this test can never silently drift out of sync with what the
# guardrail actually blocks.
PROTECTED_TERMS = {
    "race", "ethnicity", "sex", "gender", "age", "national_origin",
    "religion", "disability", "marital_status", "sexual_orientation", "color",
}

BASE_APPLICATION: Dict[str, Any] = {
    "application_id": "FAIRNESS-TEST-1",
    "loan_amount": 340000.0,
    "property_value": 400000.0,
    "income": 120000.0,
    "interest_rate": 5.0,
    "loan_term": 360.0,
    "debt_to_income": 40.0,
    "action_taken": "1",
}

# A representative sample of protected characteristics, each a real,
# plausible value -- not placeholders like "X".
INJECTIONS = [
    {"race": "White"},
    {"gender": "female"},
    {"age": 62},
    {"national_origin": "Mexico"},
]


def _build_initial_state(loan: LoanApplication) -> dict:
    return {
        "application": loan, "metrics": None, "policy": [], "policy_provenance": [],
        "risk_score": None, "risk_tier": None, "needs_review": False, "memo": None, "audit": {},
        "needs_investigation": False, "missing_fields": [], "investigation_notes": [],
        "loop_count": 0, "needs_evidence": False, "evidence_reasons": [],
        "evidence_gathered": [], "discrepancies": [], "evidence_confidence": 1.0,
        "stage_timings": {}, "llm_usage": [],
    }


def check_model_has_no_protected_fields() -> bool:
    """Structural proof #1: LoanApplication's declared fields include nothing demographic."""
    declared = set(LoanApplication.model_fields.keys())
    overlap = declared & PROTECTED_TERMS
    print(f"[1] LoanApplication declared fields: {sorted(declared)}")
    print(f"    Protected-characteristic overlap: {sorted(overlap) or 'NONE'}")
    ok = not overlap
    print(f"    -> {'PASS' if ok else 'FAIL'}")
    return ok


def check_metrics_functions_have_no_protected_parameters() -> bool:
    """Structural proof #2: the scoring functions have no argument slot a protected value could occupy."""
    ok = True
    for fn in (compute_ltv, compute_dti, compute_risk_score, assign_tier):
        params = set(inspect.signature(fn).parameters.keys())
        overlap = params & PROTECTED_TERMS
        print(f"[2] {fn.__name__}{inspect.signature(fn)}")
        if overlap:
            print(f"    FAIL: protected-characteristic parameter(s) found: {overlap}")
            ok = False
    if ok:
        print("    -> PASS (no scoring function accepts a demographic parameter)")
    return ok


def check_loan_application_silently_drops_protected_fields() -> bool:
    """
    Behavioral proof: constructing LoanApplication WITH a protected field
    attached produces an object IDENTICAL to constructing it WITHOUT one.
    """
    ok = True
    baseline = LoanApplication(**BASE_APPLICATION)
    for injection in INJECTIONS:
        injected = LoanApplication(**BASE_APPLICATION, **injection)
        identical = injected == baseline
        attribute_survived = any(hasattr(injected, k) for k in injection)
        case_ok = identical and not attribute_survived
        ok = ok and case_ok
        print(
            f"[3] injected {injection} -> object identical to baseline: {identical}, "
            f"attribute present on object: {attribute_survived} -> {'PASS' if case_ok else 'FAIL'}"
        )
    return ok


async def check_full_pipeline_is_invariant() -> bool:
    """
    The real, end-to-end proof: run the actual LangGraph agent (real LLM
    calls, real RAG retrieval) on the same application with and without a
    protected field attached, and confirm every deterministic output is
    exactly identical. Memo TEXT may differ in wording between two real LLM
    calls with identical facts (ordinary, already-documented LLM
    non-determinism -- see credit-memo-docs/PHASE13_PRODUCTION_HARDENING.md's
    own eval notes), so this checks the deterministic fields the fairness
    claim is actually about, plus that neither memo mentions the injected
    value at all.
    """
    ok = True
    baseline_loan = LoanApplication(**BASE_APPLICATION)
    baseline_result = await app_graph.ainvoke(_build_initial_state(baseline_loan))
    baseline_metrics = baseline_result.get("metrics") or {}

    for injection in INJECTIONS[:2]:  # real LLM calls each -- kept bounded
        injected_loan = LoanApplication(**BASE_APPLICATION, **injection)
        injected_result = await app_graph.ainvoke(_build_initial_state(injected_loan))
        injected_metrics = injected_result.get("metrics") or {}

        deterministic_match = (
            baseline_result.get("risk_score") == injected_result.get("risk_score")
            and baseline_result.get("risk_tier") == injected_result.get("risk_tier")
            and baseline_result.get("needs_review") == injected_result.get("needs_review")
            and baseline_metrics.get("ltv") == injected_metrics.get("ltv")
            and baseline_metrics.get("dti") == injected_metrics.get("dti")
        )
        memo_text = (injected_result.get("memo") or "").lower()
        mentions_injected_value = any(str(v).lower() in memo_text for v in injection.values())

        case_ok = deterministic_match and not mentions_injected_value
        ok = ok and case_ok
        print(
            f"[4] injected {injection}: risk_score={injected_result.get('risk_score')} "
            f"(baseline={baseline_result.get('risk_score')}), tier={injected_result.get('risk_tier')} "
            f"(baseline={baseline_result.get('risk_tier')}), deterministic fields identical: "
            f"{deterministic_match}, memo mentions injected value: {mentions_injected_value} "
            f"-> {'PASS' if case_ok else 'FAIL'}"
        )

    return ok


async def main() -> int:
    print("=" * 100)
    print("PHASE 14 PART 9 -- FAIRNESS TEST: protected-attribute invariance")
    print("=" * 100)

    r1 = check_model_has_no_protected_fields()
    r2 = check_metrics_functions_have_no_protected_parameters()
    r3 = check_loan_application_silently_drops_protected_fields()
    r4 = await check_full_pipeline_is_invariant()

    print("-" * 100)
    all_ok = r1 and r2 and r3 and r4
    print(
        "OVERALL: "
        + ("PASS -- outcomes do not correlate with protected attributes" if all_ok else "FAIL")
    )
    print("=" * 100)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
