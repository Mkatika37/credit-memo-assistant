"""
Phase 13 Part A -- eval runner.

    python -m eval.run

Runs every case in eval/golden_dataset.py through the real LangGraph agent
(app.agent.app_graph) -- real LLM calls, real ChromaDB retrieval, real
evidence-document lookups, no mocks -- and scores the result against known
ground truth. Prints a per-case table plus a scored summary.

Exits non-zero if either safety-critical check (citation validity or
grounding) falls short of 100%, so this can gate a CI pipeline later.
"""

import asyncio
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

from app.agent import app_graph
from app.models import LoanApplication
from eval.golden_dataset import CORE_POLICY_IDS, GOLDEN_CASES
from eval.grounding import ungrounded_numbers

POLICIES_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"
VALID_POLICY_IDS = {p.stem for p in POLICIES_DIR.glob("*.txt")}
CITATION_RE = re.compile(r"\[(LEND-\d{3})\]")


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


def _close(a, b, tol=0.01) -> bool:
    if a is None or b is None:
        return a == b
    return abs(a - b) <= tol


def _retrieved_ids(policy_list: List[str]) -> set:
    return {m for p in policy_list for m in CITATION_RE.findall(p)}


async def run_case(case: Dict[str, Any]) -> Dict[str, Any]:
    loan = LoanApplication(**case["application"])
    result = await app_graph.ainvoke(_build_initial_state(loan))

    expected = case["expected"]
    metrics = result.get("metrics") or {}
    memo = result.get("memo", "") or ""

    metrics_ok = (
        _close(metrics.get("ltv"), expected["ltv"])
        and _close(metrics.get("dti"), expected["dti"])
        and _close(result.get("risk_score"), expected["risk_score"], tol=0.001)
        and result.get("risk_tier") == expected["risk_tier"]
    )

    retrieved = _retrieved_ids(result.get("policy", []))
    policy_hits = len(CORE_POLICY_IDS & retrieved)

    cited = CITATION_RE.findall(memo)
    invalid_citations = sorted({c for c in cited if c not in VALID_POLICY_IDS})

    facts = {
        "application": case["application"],
        "metrics": metrics,
        "risk_score": result.get("risk_score"),
        "policy": result.get("policy"),
        "investigation_notes": result.get("investigation_notes"),
        "missing_fields": result.get("missing_fields"),
        "evidence_gathered": result.get("evidence_gathered"),
        "discrepancies": result.get("discrepancies"),
        "evidence_confidence": result.get("evidence_confidence"),
    }
    bad_numbers = ungrounded_numbers(memo, facts)

    review_ok = result.get("needs_review") == expected["needs_review"]

    expected_loop = 2 if expected.get("expect_investigation") else 0
    loop_ok = result.get("loop_count", 0) == expected_loop

    discrepancies = result.get("discrepancies", [])
    discrepancy_checked = bool(
        expected.get("expect_discrepancy_field") or expected.get("expect_no_discrepancy")
    )
    if expected.get("expect_discrepancy_field"):
        discrepancy_ok = any(d.get("field") == expected["expect_discrepancy_field"] for d in discrepancies)
    elif expected.get("expect_no_discrepancy"):
        discrepancy_ok = discrepancies == []
    else:
        discrepancy_ok = True

    return {
        "id": case["id"],
        "category": case["category"],
        "metrics_ok": metrics_ok,
        "metrics_detail": {
            "ltv": (metrics.get("ltv"), expected["ltv"]),
            "dti": (metrics.get("dti"), expected["dti"]),
            "risk_score": (result.get("risk_score"), expected["risk_score"]),
            "risk_tier": (result.get("risk_tier"), expected["risk_tier"]),
        },
        "policy_hits": policy_hits,
        "policy_expected": len(CORE_POLICY_IDS),
        "cited_ids": cited,
        "invalid_citations": invalid_citations,
        "bad_numbers": bad_numbers,
        "review_ok": review_ok,
        "review_detail": (result.get("needs_review"), expected["needs_review"]),
        "loop_ok": loop_ok,
        "loop_detail": (result.get("loop_count", 0), expected_loop),
        "discrepancy_ok": discrepancy_ok,
        "discrepancy_checked": discrepancy_checked,
        "memo_chars": len(memo),
    }


def _mark(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def print_report(results: List[Dict[str, Any]]) -> float:
    n = len(results)
    col = "{:<32}{:<24}{:<10}{:<12}{:<12}{:<12}{:<10}{:<10}{:<8}"
    print("\n" + "=" * 130)
    print("PHASE 13 EVAL REPORT -- AI Credit Memo Assistant")
    print("=" * 130)
    print(col.format("CASE", "CATEGORY", "METRICS", "POLICY HIT", "CITATIONS", "GROUNDING", "REVIEW", "LOOP", "OVERALL"))
    print("-" * 130)

    for r in results:
        citations_ok = not r["invalid_citations"]
        grounding_ok = not r["bad_numbers"]
        overall = (
            r["metrics_ok"] and citations_ok and grounding_ok
            and r["review_ok"] and r["loop_ok"] and r["discrepancy_ok"]
        )
        print(col.format(
            r["id"][:31],
            r["category"],
            _mark(r["metrics_ok"]),
            f"{r['policy_hits']}/{r['policy_expected']}",
            _mark(citations_ok),
            _mark(grounding_ok),
            _mark(r["review_ok"]),
            _mark(r["loop_ok"]),
            _mark(overall),
        ))
        if not overall:
            if not r["metrics_ok"]:
                print(f"    metrics mismatch: {r['metrics_detail']}")
            if not citations_ok:
                print(f"    invalid citations: {r['invalid_citations']}")
            if not grounding_ok:
                print(f"    ungrounded numbers in memo: {r['bad_numbers']}")
            if not r["review_ok"]:
                print(f"    needs_review mismatch (got, expected): {r['review_detail']}")
            if not r["loop_ok"]:
                print(f"    loop_count mismatch (got, expected): {r['loop_detail']}")
            if not r["discrepancy_ok"]:
                print(f"    discrepancy handling failed for case '{r['id']}'")

    metric_rate = sum(r["metrics_ok"] for r in results) / n
    policy_rate = sum(r["policy_hits"] for r in results) / sum(r["policy_expected"] for r in results)
    citation_cases_ok = sum(not r["invalid_citations"] for r in results)
    citation_rate = citation_cases_ok / n
    grounding_cases_ok = sum(not r["bad_numbers"] for r in results)
    grounding_rate = grounding_cases_ok / n
    review_rate = sum(r["review_ok"] for r in results) / n
    loop_rate = sum(r["loop_ok"] for r in results) / n
    discrepancy_cases = [r for r in results if r["discrepancy_checked"]]
    discrepancy_rate = (
        sum(r["discrepancy_ok"] for r in discrepancy_cases) / len(discrepancy_cases)
        if discrepancy_cases else 1.0
    )

    overall_score = (
        metric_rate + policy_rate + citation_rate + grounding_rate
        + review_rate + loop_rate + discrepancy_rate
    ) / 7

    print("-" * 130)
    print(f"Cases run:                         {n}")
    print(f"Metric correctness (LTV/DTI/tier):  {metric_rate:.0%}  ({sum(r['metrics_ok'] for r in results)}/{n})")
    print(f"Policy retrieval hit rate:          {policy_rate:.0%}  ({sum(r['policy_hits'] for r in results)}/{sum(r['policy_expected'] for r in results)} core citations found)")
    print(f"Citation validity (SAFETY-CRITICAL): {citation_rate:.0%}  ({citation_cases_ok}/{n} cases, zero hallucinated policy IDs)")
    print(f"Grounding / no invented numbers (SAFETY-CRITICAL): {grounding_rate:.0%}  ({grounding_cases_ok}/{n} cases)")
    print(f"Review-flag correctness:            {review_rate:.0%}  ({sum(r['review_ok'] for r in results)}/{n})")
    print(f"Investigation-loop correctness:      {loop_rate:.0%}  ({sum(r['loop_ok'] for r in results)}/{n})")
    print(f"Discrepancy-handling correctness:    {discrepancy_rate:.0%}  ({sum(r['discrepancy_ok'] for r in discrepancy_cases)}/{len(discrepancy_cases)} evidence cases)")
    print("-" * 130)
    print(f"OVERALL SCORE: {overall_score:.1%}")
    if citation_rate < 1.0 or grounding_rate < 1.0:
        print("WARNING: a safety-critical check (citation validity / grounding) is below 100%.")
    print("=" * 130 + "\n")

    return overall_score if (citation_rate == 1.0 and grounding_rate == 1.0) else -1.0


async def main() -> int:
    # Sequential, not concurrent (asyncio.gather) -- this is a correctness
    # harness, not a throughput benchmark, and running 20 real LLM calls at
    # once risks tripping the provider's own rate limits and adding new,
    # unrelated flakiness on top of the known non-determinism this suite
    # already has to account for (see eval/golden_dataset.py's docstring).
    results = []
    for case in GOLDEN_CASES:
        results.append(await run_case(case))
    score = print_report(results)
    return 0 if score >= 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
