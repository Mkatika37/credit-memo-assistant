"""
Phase 10.1 — generate synthetic supporting documents per applicant.

Reads the already-ingested HMDA sample (data/hmda_sample.csv, each row has an
application_id from scripts/ingest_hmda.py) and, for a sample of applicants
with complete loan/property/income data, writes four JSON documents under
data/documents/{application_id}/:

    income_verification.json
    appraisal.json
    credit_summary.json
    bank_summary.json

Most applicants get internally CONSISTENT documents (verified figures roughly
match the stated application figures). A deliberate minority get INCONSISTENT
documents — verified income below stated income, or appraised value below
stated property value — so Phase 10.3's evidence-gathering agent has real
discrepancies to find and recompute against.

No demographic data is read from the HMDA sample or written to any document
(per HMDA_DATA.md / PROJECT_SPEC.md).

This script is pure Python — no LLM calls. Document contents are randomized
with a fixed seed so the sample is reproducible.
"""

import json
import os
import random
from pathlib import Path

import pandas as pd

SEED = 7
SAMPLE_PATH = "data/hmda_sample.csv"
OUT_DIR = Path("data/documents")

N_APPLICANTS = 40
N_INCOME_DISCREPANCY = 6
N_APPRAISAL_DISCREPANCY = 6

BUREAUS = ["Experian", "Equifax", "TransUnion"]
EMPLOYERS = [
    "Dominion Logistics LLC", "Commonwealth Health Partners", "Blue Ridge Manufacturing",
    "Tidewater Systems Inc.", "Piedmont Retail Group", "Capitol Consulting Associates",
    "Appalachian Energy Co.", "Chesapeake Financial Services", "Old Dominion Freight Corp.",
    "Shenandoah Tech Solutions",
]
VERIFIERS = ["The Work Number (Equifax)", "Truv Income Verification", "Argyle Verification Services"]
APPRAISAL_FIRMS = [
    "Rappahannock Appraisal Group", "James River Valuation Services",
    "Blue Ridge Appraisal Partners", "Commonwealth Real Estate Appraisers",
    "Tidewater Valuation Co.",
]
BANKS = [
    "Virginia Community Bank", "Old Dominion Federal Credit Union",
    "Commonwealth National Bank", "Chesapeake Savings & Trust", "Piedmont Trust Bank",
]


def load_candidates() -> pd.DataFrame:
    df = pd.read_csv(SAMPLE_PATH)
    complete = df.dropna(subset=["property_value", "income", "debt_to_income"])
    return complete[complete["income"] > 0]


def build_income_verification(app_id: str, stated_income: float, discrepancy: bool, rng: random.Random) -> dict:
    if discrepancy:
        factor = rng.uniform(0.62, 0.82)
        note = (
            "Base salary confirmed with employer; stated income appears to have "
            "included bonus/commission or co-applicant earnings not substantiated "
            "by this verification."
        )
    else:
        factor = rng.uniform(0.97, 1.03)
        note = "Verified income is consistent with the amount stated on the application."

    verified_annual = round(stated_income * factor, -2)
    return {
        "application_id": app_id,
        "document_type": "income_verification",
        "verifier": rng.choice(VERIFIERS),
        "employer_name": rng.choice(EMPLOYERS),
        "employment_status": rng.choice(["Full-time, 3+ yrs tenure", "Full-time, 1-3 yrs tenure", "Full-time, salaried"]),
        "verification_method": rng.choice(["Pay stubs (2 most recent) + W-2", "Employer letter + W-2", "Direct employer/payroll feed"]),
        "verification_date": "2025-11-04",
        "stated_annual_income": round(stated_income, 2),
        "verified_annual_income": verified_annual,
        "verified_monthly_income": round(verified_annual / 12, 2),
        "notes": note,
    }


def build_appraisal(app_id: str, stated_value: float, discrepancy: bool, rng: random.Random) -> dict:
    if discrepancy:
        factor = rng.uniform(0.80, 0.91)
        note = (
            "Comparable sales in the subject's market area support a valuation "
            "below the contract/stated price; condition and recent comps did not "
            "justify the higher figure."
        )
    else:
        factor = rng.uniform(0.97, 1.02)
        note = "Appraised value is consistent with the stated property value."

    appraised = round(stated_value * factor, -2)
    return {
        "application_id": app_id,
        "document_type": "appraisal",
        "appraiser_firm": rng.choice(APPRAISAL_FIRMS),
        "appraisal_date": "2025-11-08",
        "appraisal_method": "Sales Comparison Approach",
        "comparable_count": rng.randint(3, 5),
        "condition_rating": rng.choice(["C2", "C3", "C4"]),
        "stated_property_value": round(stated_value, 2),
        "appraised_value": appraised,
        "notes": note,
    }


def build_credit_summary(app_id: str, monthly_debt: float, rng: random.Random) -> dict:
    return {
        "application_id": app_id,
        "document_type": "credit_summary",
        "bureau": rng.choice(BUREAUS),
        "report_date": "2025-11-02",
        "credit_score": rng.randint(620, 800),
        "open_tradelines": rng.randint(4, 12),
        "total_monthly_debt_payments": round(monthly_debt, 2),
        "delinquencies_24mo": rng.choices([0, 1, 2], weights=[0.8, 0.15, 0.05])[0],
        "bankruptcies": 0,
        "collections_count": rng.choices([0, 1], weights=[0.85, 0.15])[0],
        "notes": "Standard tri-merge credit summary; no demographic data included.",
    }


def build_bank_summary(app_id: str, verified_monthly_income: float, rng: random.Random) -> dict:
    avg_deposits = round(verified_monthly_income * rng.uniform(0.95, 1.05), 2)
    return {
        "application_id": app_id,
        "document_type": "bank_summary",
        "bank_name": rng.choice(BANKS),
        "statement_period": "Trailing 3 months",
        "average_monthly_balance": round(avg_deposits * rng.uniform(0.8, 2.5), 2),
        "average_monthly_deposits": avg_deposits,
        "overdrafts_12mo": rng.choices([0, 1], weights=[0.9, 0.1])[0],
        "account_age_years": rng.randint(2, 15),
        "notes": "Deposits reflect verified income, not the amount stated on the application.",
    }


def generate():
    rng = random.Random(SEED)
    candidates = load_candidates()
    sample = candidates.sample(n=min(N_APPLICANTS, len(candidates)), random_state=SEED).reset_index(drop=True)

    app_ids = sample["application_id"].tolist()
    rng.shuffle(app_ids)
    income_discrepancy_ids = set(app_ids[:N_INCOME_DISCREPANCY])
    appraisal_discrepancy_ids = set(app_ids[N_INCOME_DISCREPANCY:N_INCOME_DISCREPANCY + N_APPRAISAL_DISCREPANCY])

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {}

    for _, row in sample.iterrows():
        app_id = row["application_id"]
        stated_income = float(row["income"])
        stated_property_value = float(row["property_value"])
        dti = float(row["debt_to_income"])
        monthly_debt = round((dti / 100.0) * (stated_income / 12.0), 2)

        has_income_disc = app_id in income_discrepancy_ids
        has_appraisal_disc = app_id in appraisal_discrepancy_ids

        income_doc = build_income_verification(app_id, stated_income, has_income_disc, rng)
        appraisal_doc = build_appraisal(app_id, stated_property_value, has_appraisal_disc, rng)
        credit_doc = build_credit_summary(app_id, monthly_debt, rng)
        bank_doc = build_bank_summary(app_id, income_doc["verified_monthly_income"], rng)

        app_dir = OUT_DIR / app_id
        app_dir.mkdir(parents=True, exist_ok=True)
        (app_dir / "income_verification.json").write_text(json.dumps(income_doc, indent=2))
        (app_dir / "appraisal.json").write_text(json.dumps(appraisal_doc, indent=2))
        (app_dir / "credit_summary.json").write_text(json.dumps(credit_doc, indent=2))
        (app_dir / "bank_summary.json").write_text(json.dumps(bank_doc, indent=2))

        discrepancy_type = "income" if has_income_disc else ("appraisal" if has_appraisal_disc else "none")
        manifest[app_id] = {
            "discrepancy_type": discrepancy_type,
            "stated_income": stated_income,
            "verified_income": income_doc["verified_annual_income"],
            "stated_property_value": stated_property_value,
            "appraised_value": appraisal_doc["appraised_value"],
        }

    (OUT_DIR / "_manifest.json").write_text(json.dumps(manifest, indent=2))

    print(f"Generated documents for {len(sample)} applicants under {OUT_DIR}/")
    print(f"  consistent: {len(sample) - N_INCOME_DISCREPANCY - N_APPRAISAL_DISCREPANCY}")
    print(f"  income discrepancy: {N_INCOME_DISCREPANCY}")
    print(f"  appraisal discrepancy: {N_APPRAISAL_DISCREPANCY}")
    return manifest


if __name__ == "__main__":
    generate()
