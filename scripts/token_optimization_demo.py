"""
Phase 13 Part C -- demonstrates the one prompt-trimming optimization real
data: the "before" shape (draft_memo_node's payload prior to Part C) against
the "after" shape (app.nodes._build_memo_facts, what production sends today).

Both shapes are run through the real app.llm.draft_memo() -- two real LLM
calls per case -- so the token counts are actual API-reported usage, not an
estimate.

    python -m scripts.token_optimization_demo
"""

import asyncio

from app.agent import app_graph
from app.llm import draft_memo
from app.models import LoanApplication
from app.nodes import _build_memo_facts
from app.observability import extract_usage

CASES = [
    {
        "id": "clean_low (common path, all fields present, no evidence)",
        "application": {
            "application_id": "DEMO-CLEAN-1", "loan_amount": 240000.0, "property_value": 400000.0,
            "income": 100000.0, "interest_rate": 3.5, "loan_term": 360.0,
            "debt_to_income": 25.0, "action_taken": "1",
        },
    },
    {
        "id": "evidence_discrepancy (VA-000260, real appraisal discrepancy)",
        "application": {
            "application_id": "VA-000260", "loan_amount": 605000.0, "property_value": 615000.0,
            "income": 148000.0, "interest_rate": 6.125, "loan_term": 360.0,
            "debt_to_income": 46.0, "action_taken": "1",
        },
    },
]


def _build_initial_state(loan: LoanApplication) -> dict:
    return {
        "application": loan, "metrics": None, "policy": [], "risk_score": None,
        "risk_tier": None, "needs_review": False, "memo": None, "audit": {},
        "needs_investigation": False, "missing_fields": [], "investigation_notes": [],
        "loop_count": 0, "needs_evidence": False, "evidence_reasons": [],
        "evidence_gathered": [], "discrepancies": [], "evidence_confidence": 1.0,
        "stage_timings": {}, "llm_usage": [],
    }


def _legacy_facts(state: dict) -> dict:
    """
    The exact pre-Phase-13-Part-C shape draft_memo_node used to build: the
    full raw application object (including application_id and the
    uninterpreted action_taken code) plus five keys always present even
    when empty. Kept here only to measure the win against -- production no
    longer builds this.
    """
    app = state.get("application")
    return {
        "metrics": state.get("metrics"),
        "risk_score": state.get("risk_score"),
        "risk_tier": state.get("risk_tier"),
        "policies": state.get("policy"),
        "investigation_notes": state.get("investigation_notes"),
        "missing_fields": state.get("missing_fields"),
        "evidence_gathered": state.get("evidence_gathered"),
        "discrepancies": state.get("discrepancies"),
        "evidence_confidence": state.get("evidence_confidence"),
        "application": app.model_dump() if app else None,
    }


async def main() -> None:
    print("\n" + "=" * 100)
    print("PHASE 13 PART C -- prompt-trimming optimization: before vs after (real API token counts)")
    print("=" * 100)

    totals = {"before": 0, "after": 0}

    for case in CASES:
        loan = LoanApplication(**case["application"])
        # Phase 14 Part 8: the graph's LLM-calling nodes are async now, so
        # this needs ainvoke() -- draft_memo() itself (below) stays sync,
        # it's not part of the graph and has no reason to be async here.
        state = await app_graph.ainvoke(_build_initial_state(loan))

        old_facts = _legacy_facts(state)
        new_facts = _build_memo_facts(state)

        _, old_response = draft_memo(old_facts)
        _, new_response = draft_memo(new_facts)

        old_usage = extract_usage(old_response)
        new_usage = extract_usage(new_response)

        old_tokens = old_usage["prompt_tokens"]
        new_tokens = new_usage["prompt_tokens"]
        reduction = (old_tokens - new_tokens) / old_tokens * 100 if old_tokens else 0.0

        totals["before"] += old_tokens
        totals["after"] += new_tokens

        print(f"\nCase: {case['id']}")
        print(f"  BEFORE (raw application + always-present empty keys): {old_tokens} prompt tokens")
        print(f"  AFTER  (computed facts only, empty keys omitted):     {new_tokens} prompt tokens")
        print(f"  Reduction: {reduction:.1f}%")

    overall = (totals["before"] - totals["after"]) / totals["before"] * 100 if totals["before"] else 0.0
    print("\n" + "-" * 100)
    print(f"TOTAL prompt tokens across {len(CASES)} case(s): before={totals['before']}, after={totals['after']}")
    print(f"OVERALL REDUCTION: {overall:.1f}%")
    print("=" * 100 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
