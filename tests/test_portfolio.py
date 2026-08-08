"""
Phase 11.1 (PHASE11_POLICY_IMPACT.md, Part A) — the portfolio store.
Pure Python/SQLite, no LLM calls, so this runs fast.
"""

import json

from app.db import get_portfolio, init_db, save_portfolio_entries
from app.metrics import assign_tier, compute_ltv, compute_risk_score
from app.tools import load_portfolio
from scripts.build_portfolio import build, load_scorable_applications


def test_build_scores_every_entry_deterministically():
    entries = build()
    assert len(entries) > 0

    df = load_scorable_applications().set_index("application_id")
    sample = entries[0]
    row = df.loc[sample["application_id"]]

    expected_ltv = compute_ltv(row["loan_amount"], row["property_value"])
    expected_score = compute_risk_score(expected_ltv, row["debt_to_income"], row["interest_rate"])
    expected_tier = assign_tier(expected_score)

    assert abs(sample["ltv"] - expected_ltv) < 0.01
    assert sample["dti"] == row["debt_to_income"]
    assert abs(sample["risk_score"] - expected_score) < 0.001
    assert sample["tier"] == expected_tier
    assert sample["tier"] in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
    assert sample["current_status"] != ""


def test_portfolio_persists_and_is_idempotent():
    entries = build()
    stored = get_portfolio()
    assert len(stored) == len(entries)

    ids = [r["application_id"] for r in stored]
    assert len(ids) == len(set(ids))  # no duplicates

    # Re-running build() (a second ingest) must upsert, not duplicate rows.
    build()
    assert len(get_portfolio()) == len(entries)


def test_load_portfolio_mcp_tool_matches_db():
    build()
    raw = load_portfolio()
    via_tool = json.loads(raw)
    via_db = get_portfolio()

    assert len(via_tool) == len(via_db)
    assert {r["application_id"] for r in via_tool} == {r["application_id"] for r in via_db}
    first = via_tool[0]
    assert set(first.keys()) == {
        "application_id", "ltv", "dti", "risk_score", "tier", "current_status",
        "loan_amount", "interest_rate",
    }
