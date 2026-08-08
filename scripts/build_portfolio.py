"""
Phase 11.1 (PHASE11_POLICY_IMPACT.md, Part A) — build the portfolio store.

Reads the already-ingested HMDA sample (data/hmda_sample.csv, each row has an
application_id from scripts/ingest_hmda.py), scores every application with
complete underwriting data through the same deterministic engine the memo
graph uses (app/metrics.py), and persists the result into the `portfolio`
table (app/db.py) as the "current book" Phase 11 Part B will later re-run
under changed policy thresholds.

Pure Python, no LLM calls -- ltv/dti/risk_score/tier are exactly what
compute_metrics_node/assess_risk_node would produce for the same application.

Applications missing property_value, income, debt_to_income, or
interest_rate are skipped: HMDA_DATA.md notes denied/withdrawn applications
often lack these fields, and scoring them would just reflect missing data as
maximum risk (metrics.py's None-handling) rather than a real assessment --
not a meaningful portfolio entry.
"""

import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parent.parent))

from app.db import init_db, save_portfolio_entries
from app.metrics import compute_ltv, compute_risk_score, assign_tier

SAMPLE_PATH = "data/hmda_sample.csv"

# HMDA action_taken codes (HMDA_DATA.md: "for context only"), mapped to a
# readable current_status for the portfolio.
ACTION_TAKEN_STATUS = {
    "1": "originated",
    "1.0": "originated",
    "2": "approved_not_accepted",
    "2.0": "approved_not_accepted",
    "3": "denied",
    "3.0": "denied",
    "4": "withdrawn",
    "4.0": "withdrawn",
    "5": "incomplete",
    "5.0": "incomplete",
    "6": "purchased",
    "6.0": "purchased",
    "7": "preapproval_denied",
    "7.0": "preapproval_denied",
    "8": "preapproval_approved_not_accepted",
    "8.0": "preapproval_approved_not_accepted",
}


def load_scorable_applications() -> pd.DataFrame:
    df = pd.read_csv(SAMPLE_PATH)
    complete = df.dropna(subset=["property_value", "income", "debt_to_income", "interest_rate"])
    return complete[complete["income"] > 0]


def build() -> list[dict]:
    df = load_scorable_applications()

    entries = []
    for _, row in df.iterrows():
        ltv = compute_ltv(row["loan_amount"], row["property_value"])
        dti = float(row["debt_to_income"])
        score = compute_risk_score(ltv, dti, row["interest_rate"])
        tier = assign_tier(score)
        status = ACTION_TAKEN_STATUS.get(str(row.get("action_taken")), "unknown")

        entries.append({
            "application_id": row["application_id"],
            "ltv": round(ltv, 4) if ltv is not None else None,
            "dti": dti,
            "risk_score": round(score, 4),
            "tier": tier,
            "current_status": status,
            "loan_amount": float(row["loan_amount"]),
            "interest_rate": float(row["interest_rate"]),
        })

    init_db()
    save_portfolio_entries(entries)
    return entries


if __name__ == "__main__":
    entries = build()
    print(f"Persisted {len(entries)} scored applications to the portfolio table.")

    counts: dict[str, int] = {}
    for e in entries:
        counts[e["tier"]] = counts.get(e["tier"], 0) + 1
    for tier in ["LOW", "MEDIUM", "HIGH", "CRITICAL"]:
        if tier in counts:
            print(f"  {tier}: {counts[tier]}")
