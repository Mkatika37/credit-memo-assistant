import json
import pandas as pd
from typing import Optional
from fastmcp import FastMCP
from app.metrics import compute_ltv, compute_dti, compute_risk_score, assign_tier
from app.rag import retrieve_policy as rag_retrieve_policy

# Initialize the FastMCP server
mcp = FastMCP("CreditMemoAssistant")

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
