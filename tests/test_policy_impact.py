"""
Phase 11 Part B (PHASE11_POLICY_IMPACT.md) — the policy-diff engine.

The three proof cases the doc calls out:
  1. No-op change -> zero loans change tier.
  2. Tightening DTI 43%->40% -> loans in the 40-43% DTI band move to a
     higher tier; report names the count and exposure.
  3. Tightening LTV 95%->90% -> loans in the 90-95% LTV band get newly
     flagged.

Re-scoring itself (simulate_policy_change/summarize_impact) is pure Python
and needs no LLM -- those tests run fast. parse_policy_change and
run_policy_impact call the real LLM (same pattern as the rest of this repo's
test suite).
"""

import asyncio

import pytest

from app.policy import NAMED_THRESHOLDS
from app.policy_impact import (
    parse_policy_change,
    run_policy_impact,
    simulate_policy_change,
    summarize_impact,
)
from scripts.build_portfolio import build


@pytest.fixture(scope="module", autouse=True)
def portfolio():
    return build()


def _parse(instruction: str) -> dict:
    # Phase 14 Part 8: parse_policy_change is async now (part of the real
    # POST /policy-impact request path) -- asyncio.run() calls it from
    # these ordinary sync test functions without pulling in pytest-asyncio.
    return asyncio.run(parse_policy_change(instruction))


def _run_impact(instruction: str) -> dict:
    return asyncio.run(run_policy_impact(instruction))


def test_no_op_change_zero_tier_changes():
    results = simulate_policy_change({})
    assert len(results) > 0
    assert all(r["tier_changed"] is False for r in results)
    assert all(r["old_tier"] == r["new_tier"] for r in results)


def test_simulation_is_deterministic():
    a = simulate_policy_change({"dti_qm_limit": 40.0})
    b = simulate_policy_change({"dti_qm_limit": 40.0})
    assert a == b


def test_unknown_threshold_rejected():
    with pytest.raises(ValueError):
        simulate_policy_change({"macro_stress_offset": 1.0})


def test_dti_tightening_flags_the_40_to_43_band():
    changes = {"dti_qm_limit": 40.0}
    results = simulate_policy_change(changes)

    newly_flagged = [r for r in results if r["newly_flagged"]]
    assert len(newly_flagged) > 0
    # Only dti_qm_limit moved -- every newly-flagged loan's DTI must sit in
    # the band the change actually touched, nothing outside it.
    assert all(40.0 < r["dti"] <= 43.0 for r in newly_flagged)
    # LTV/rate weights are untouched, so no loan can be newly flagged by them.
    assert all(r["old_risk_score"] <= r["new_risk_score"] for r in results)

    summary = summarize_impact(results, changes)
    assert summary["loans_newly_flagged"] == len(newly_flagged)
    expected_exposure = round(sum(r["loan_amount"] for r in newly_flagged), 2)
    assert summary["exposure_newly_flagged"] == expected_exposure
    assert summary["exposure_newly_flagged"] > 0

    dti_segment = next(s for s in summary["driving_segments"] if s["threshold"] == "dti_qm_limit")
    assert dti_segment["band"] == [40.0, 43.0]
    assert dti_segment["newly_flagged_in_band"] == len(newly_flagged)


def test_ltv_tightening_flags_the_90_to_95_band():
    changes = {"ltv_high_risk_threshold": 90.0}
    results = simulate_policy_change(changes)

    newly_flagged = [r for r in results if r["newly_flagged"]]
    assert len(newly_flagged) > 0
    assert all(90.0 < r["ltv"] <= 95.0 for r in newly_flagged)

    summary = summarize_impact(results, changes)
    ltv_segment = next(s for s in summary["driving_segments"] if s["threshold"] == "ltv_high_risk_threshold")
    assert ltv_segment["band"] == [90.0, 95.0]
    assert ltv_segment["newly_flagged_in_band"] == len(newly_flagged)


def test_dti_and_ltv_changes_produce_different_impact():
    dti_summary = summarize_impact(
        simulate_policy_change({"dti_qm_limit": 40.0}), {"dti_qm_limit": 40.0}
    )
    ltv_summary = summarize_impact(
        simulate_policy_change({"ltv_high_risk_threshold": 90.0}), {"ltv_high_risk_threshold": 90.0}
    )
    assert dti_summary["loans_newly_flagged"] != ltv_summary["loans_newly_flagged"]
    assert dti_summary["exposure_newly_flagged"] != ltv_summary["exposure_newly_flagged"]


def test_parse_policy_change_maps_dti_instruction():
    changes = _parse("Tighten DTI limit from 43% to 40%")
    assert changes == {"dti_qm_limit": 40.0}


def test_parse_policy_change_maps_ltv_instruction():
    changes = _parse("Lower max LTV from 95% to 90%")
    assert changes == {"ltv_high_risk_threshold": 90.0}


def test_parse_policy_change_rejects_unsupported_instruction():
    # Macro-stress offset isn't a parameter that exists anywhere in
    # app/metrics.py, so the engine must not invent one.
    changes = _parse("Increase the macro-stress offset")
    assert changes == {}


def test_run_policy_impact_end_to_end():
    outcome = _run_impact("Tighten DTI limit from 43% to 40%")

    assert outcome["policy_change"] == {"dti_qm_limit": 40.0}
    assert len(outcome["results"]) > 0
    assert outcome["summary"]["loans_newly_flagged"] > 0

    report = outcome["report"]
    assert report
    assert "simulation" in report.lower()
    assert str(outcome["summary"]["loans_newly_flagged"]) in report


def test_run_policy_impact_unsupported_instruction_runs_no_simulation():
    outcome = _run_impact("Increase the macro-stress offset")
    assert outcome["policy_change"] == {}
    assert outcome["results"] == []
    assert outcome["summary"] is None
    assert "No simulation was run" in outcome["report"]
