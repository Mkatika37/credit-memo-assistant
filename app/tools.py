import json
import re
import pandas as pd
from pathlib import Path
from typing import Optional
from fastmcp import FastMCP
from app.metrics import compute_ltv, compute_dti, compute_risk_score, assign_tier
from app.rag import retrieve_policy as rag_retrieve_policy
from app.db import get_portfolio
from app.policy_impact import simulate_policy_change as _simulate_policy_change

# Initialize the FastMCP server
mcp = FastMCP("CreditMemoAssistant")

DOCUMENTS_DIR = Path("data/documents")
_VALID_APPLICATION_ID = re.compile(r"^[A-Za-z0-9_-]+$")


def _read_document(application_id: str, filename: str) -> str:
    """Thin wrapper: read one evidence document JSON for an application_id."""
    if not _VALID_APPLICATION_ID.match(application_id):
        return json.dumps({"error": f"invalid application_id: {application_id}"})

    path = DOCUMENTS_DIR / application_id / filename
    if not path.exists():
        return json.dumps({
            "error": f"no {filename} found for application {application_id}"
        })

    return path.read_text()

@mcp.tool()
def get_application(index: int = 0) -> str:
    """
    Get a loan application from the HMDA sample data by row index.
    Useful for testing with real data.
    """
    try:
        df = pd.read_csv("data/hmda_sample.csv")
        if index < 0 or index >= len(df):
            return json.dumps({"error": f"index out of bounds. Max index is {len(df)-1}."})
        row = df.iloc[index].to_dict()
        return json.dumps(row)
    except FileNotFoundError:
        return json.dumps({"error": "HMDA sample data not found."})

@mcp.tool()
def compute_metrics(loan_amount: float, property_value: float, monthly_debt: float, monthly_income: float, interest_rate: float) -> str:
    """
    Compute credit metrics (LTV, DTI) and the composite risk tier.
    """
    ltv = compute_ltv(loan_amount, property_value)
    dti = compute_dti(monthly_debt, monthly_income)
    score = compute_risk_score(ltv, dti, interest_rate)
    tier = assign_tier(score)
    
    return json.dumps({
        "ltv": ltv,
        "dti": dti,
        "risk_score": score,
        "risk_tier": tier
    })

@mcp.tool()
def retrieve_policy(query: str, k: int = 2) -> str:
    """
    Retrieve top k lending policies relevant to the query from the RAG store.
    """
    policies = rag_retrieve_policy(query, k=k)
    return json.dumps(policies)

@mcp.tool()
def get_income_verification(application_id: str) -> str:
    """
    Get the income verification document for an application (Phase 10 evidence).
    Thin wrapper over data/documents/{application_id}/income_verification.json.
    """
    return _read_document(application_id, "income_verification.json")

@mcp.tool()
def get_appraisal(application_id: str) -> str:
    """
    Get the property appraisal document for an application (Phase 10 evidence).
    Thin wrapper over data/documents/{application_id}/appraisal.json.
    """
    return _read_document(application_id, "appraisal.json")

@mcp.tool()
def get_credit_summary(application_id: str) -> str:
    """
    Get the credit summary document for an application (Phase 10 evidence).
    Thin wrapper over data/documents/{application_id}/credit_summary.json.
    """
    return _read_document(application_id, "credit_summary.json")

@mcp.tool()
def get_bank_summary(application_id: str) -> str:
    """
    Get the bank summary document for an application (Phase 10 evidence).
    Thin wrapper over data/documents/{application_id}/bank_summary.json.
    """
    return _read_document(application_id, "bank_summary.json")

@mcp.tool()
def load_portfolio() -> str:
    """
    Get the current scored loan portfolio (Phase 11.1 evidence).
    Thin wrapper over the `portfolio` table (app/db.py): every application
    with complete underwriting data, scored deterministically via
    app/metrics.py -- application_id, ltv, dti, risk_score, tier,
    current_status. This is the "current book" Phase 11 Part B re-scores
    under changed policy thresholds.
    """
    return json.dumps(get_portfolio())

@mcp.tool()
def simulate_policy_change(changes: dict) -> str:
    """
    Re-score the current portfolio under a changed policy (Phase 11 Part B).
    `changes` is a dict of {named_threshold: new_value} -- see
    app.policy.NAMED_THRESHOLDS for the allowed names (e.g. "dti_qm_limit",
    "ltv_high_risk_threshold"). Deterministic: the same app/metrics.py
    scoring engine as the credit-memo graph, just with different thresholds.
    Returns the before/after tier and risk score per loan; this simulates,
    it does not alter the stored portfolio.
    """
    try:
        results = _simulate_policy_change(changes)
    except ValueError as exc:
        return json.dumps({"error": str(exc)})
    return json.dumps(results)
