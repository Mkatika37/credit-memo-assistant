"""
Golden dataset for the eval suite (PHASE13_PRODUCTION_HARDENING.md Part A).

Every expected value here was computed independently with app/metrics.py's
own formulas (not copied from a live run), so the eval catches a real
regression in that math -- not just self-consistency.

`retrieve_policy_node` (app/nodes.py) always issues the same four fixed
semantic queries (LTV, DTI, rate, tier) regardless of the application, so
the policy it SHOULD retrieve is the same for every case: LEND-001..004.
That's what "expected policies cited" means here -- it is a real check of
whether the embedding search reliably hits its intended target, not a
per-case guess.

Cases marked `expect_investigation=True` deliberately sit on a tier-score
boundary or are missing a required field. Neither condition can be resolved
by the investigate node (it only reasons and appends notes -- it never
fills in missing data or changes a score), so those cases are guaranteed to
hit the loop_count cap of 2 defined in app/nodes.py::triage_node.

The three `ev_*` cases with real VA-xxxxxx application_ids point at actual
synthetic evidence documents (data/documents/<id>/*.json) generated for
Phase 10.1, so their discrepancy outcomes are real, not simulated.
"""

CORE_POLICY_IDS = {"LEND-001", "LEND-002", "LEND-003", "LEND-004"}

GOLDEN_CASES = [
    # ---- clean, complete data, no investigation/evidence path ----------- #
    {
        "id": "clean_low_1",
        "category": "clean_low",
        "application": {
            "application_id": "EVAL-LOW-1", "loan_amount": 240000.0, "property_value": 400000.0,
            "income": 100000.0, "interest_rate": 3.5, "loan_term": 360.0,
            "debt_to_income": 25.0, "action_taken": "1",
        },
        "expected": {"ltv": 60.0, "dti": 25.0, "risk_score": 0.2, "risk_tier": "LOW", "needs_review": False},
    },
    {
        "id": "clean_low_2",
        "category": "clean_low",
        "application": {
            "application_id": "EVAL-LOW-2", "loan_amount": 180000.0, "property_value": 300000.0,
            "income": 90000.0, "interest_rate": 3.75, "loan_term": 360.0,
            "debt_to_income": 20.0, "action_taken": "1",
        },
        "expected": {"ltv": 60.0, "dti": 20.0, "risk_score": 0.2, "risk_tier": "LOW", "needs_review": False},
    },
    {
        "id": "clean_low_3",
        "category": "clean_low",
        "application": {
            "application_id": "EVAL-LOW-3", "loan_amount": 150000.0, "property_value": 500000.0,
            "income": 120000.0, "interest_rate": 4.0, "loan_term": 360.0,
            "debt_to_income": 15.0, "action_taken": "1",
        },
        "expected": {"ltv": 30.0, "dti": 15.0, "risk_score": 0.2, "risk_tier": "LOW", "needs_review": False},
    },
    {
        "id": "clean_medium_1",
        "category": "clean_medium",
        "application": {
            "application_id": "EVAL-MED-1", "loan_amount": 180000.0, "property_value": 300000.0,
            "income": 95000.0, "interest_rate": 6.5, "loan_term": 360.0,
            "debt_to_income": 20.0, "action_taken": "1",
        },
        "expected": {"ltv": 60.0, "dti": 20.0, "risk_score": 0.4, "risk_tier": "MEDIUM", "needs_review": False},
    },
    {
        "id": "clean_medium_2",
        "category": "clean_medium",
        "application": {
            "application_id": "EVAL-MED-2", "loan_amount": 280000.0, "property_value": 400000.0,
            "income": 110000.0, "interest_rate": 5.25, "loan_term": 360.0,
            "debt_to_income": 39.5, "action_taken": "1",
        },
        "expected": {"ltv": 70.0, "dti": 39.5, "risk_score": 0.4, "risk_tier": "MEDIUM", "needs_review": False},
    },
    {
        "id": "clean_medium_3",
        "category": "clean_medium",
        "application": {
            "application_id": "EVAL-MED-3", "loan_amount": 200000.0, "property_value": 320000.0,
            "income": 100000.0, "interest_rate": 7.5, "loan_term": 360.0,
            "debt_to_income": 22.0, "action_taken": "1",
        },
        "expected": {"ltv": 62.5, "dti": 22.0, "risk_score": 0.4, "risk_tier": "MEDIUM", "needs_review": False},
    },
    {
        "id": "clean_high_1",
        "category": "clean_high",
        "application": {
            "application_id": "EVAL-HIGH-1", "loan_amount": 340000.0, "property_value": 400000.0,
            "income": 130000.0, "interest_rate": 9.0, "loan_term": 360.0,
            "debt_to_income": 39.5, "action_taken": "1",
        },
        "expected": {"ltv": 85.0, "dti": 39.5, "risk_score": 0.6667, "risk_tier": "HIGH", "needs_review": True},
    },
    {
        "id": "clean_high_2",
        "category": "clean_high",
        "application": {
            "application_id": "EVAL-HIGH-2", "loan_amount": 323000.0, "property_value": 380000.0,
            "income": 125000.0, "interest_rate": 6.5, "loan_term": 360.0,
            "debt_to_income": 46.5, "action_taken": "1",
        },
        "expected": {"ltv": 85.0, "dti": 46.5, "risk_score": 0.7, "risk_tier": "HIGH", "needs_review": True},
    },
    {
        # Composite score of 1.0 is only reachable with at least one of
        # LTV/DTI at or beyond its top boundary, which always also trips
        # the evidence-gathering trigger (app/nodes.py::_is_borderline_or_high) --
        # a fake application_id keeps that branch a no-op (docs "unavailable")
        # so this case can isolate the tier/review-flag check.
        "id": "clean_critical_1",
        "category": "clean_critical",
        "application": {
            "application_id": "EVAL-CRIT-1", "loan_amount": 490000.0, "property_value": 500000.0,
            "income": 150000.0, "interest_rate": 9.0, "loan_term": 360.0,
            "debt_to_income": 55.0, "action_taken": "1",
        },
        "expected": {"ltv": 98.0, "dti": 55.0, "risk_score": 1.0, "risk_tier": "CRITICAL", "needs_review": True},
    },
    {
        "id": "clean_critical_2",
        "category": "clean_critical",
        "application": {
            "application_id": "EVAL-CRIT-2", "loan_amount": 480000.0, "property_value": 490000.0,
            "income": 140000.0, "interest_rate": 8.5, "loan_term": 360.0,
            "debt_to_income": 60.0, "action_taken": "1",
        },
        "expected": {"ltv": 97.96, "dti": 60.0, "risk_score": 1.0, "risk_tier": "CRITICAL", "needs_review": True},
    },

    # ---- borderline composite score: forces the investigate loop -------- #
    {
        "id": "borderline_score_030",
        "category": "borderline_score",
        "application": {
            "application_id": "EVAL-BORDER-1", "loan_amount": 180000.0, "property_value": 300000.0,
            "income": 90000.0, "interest_rate": 5.0, "loan_term": 360.0,
            "debt_to_income": 20.0, "action_taken": "1",
        },
        "expected": {
            "ltv": 60.0, "dti": 20.0, "risk_score": 0.3, "risk_tier": "MEDIUM", "needs_review": False,
            "expect_investigation": True,
        },
    },
    {
        "id": "borderline_score_060",
        "category": "borderline_score",
        "application": {
            "application_id": "EVAL-BORDER-2", "loan_amount": 323000.0, "property_value": 380000.0,
            "income": 115000.0, "interest_rate": 7.0, "loan_term": 360.0,
            "debt_to_income": 39.5, "action_taken": "1",
        },
        "expected": {
            "ltv": 85.0, "dti": 39.5, "risk_score": 0.6, "risk_tier": "HIGH", "needs_review": True,
            "expect_investigation": True,
        },
    },

    # ---- missing required fields: also forces the investigate loop ------ #
    {
        "id": "missing_property_value",
        "category": "missing_field",
        "application": {
            "application_id": "EVAL-MISS-1", "loan_amount": 200000.0, "property_value": None,
            "income": 80000.0, "interest_rate": 4.5, "loan_term": 360.0,
            "debt_to_income": 30.0, "action_taken": "1",
        },
        "expected": {
            "ltv": None, "dti": 30.0, "risk_score": 0.5667, "risk_tier": "MEDIUM", "needs_review": False,
            "expect_investigation": True,
        },
    },
    {
        "id": "missing_interest_rate",
        "category": "missing_field",
        "application": {
            "application_id": "EVAL-MISS-2", "loan_amount": 220000.0, "property_value": 300000.0,
            "income": 95000.0, "interest_rate": None, "loan_term": 360.0,
            "debt_to_income": 32.0, "action_taken": "1",
        },
        "expected": {
            "ltv": 73.33, "dti": 32.0, "risk_score": 0.4667, "risk_tier": "MEDIUM", "needs_review": False,
            "expect_investigation": True,
        },
    },
    {
        "id": "missing_multiple_fields",
        "category": "missing_field",
        "application": {
            "application_id": "EVAL-MISS-3", "loan_amount": 150000.0, "property_value": None,
            "income": None, "interest_rate": None, "loan_term": 360.0,
            "debt_to_income": None, "action_taken": "1",
        },
        "expected": {
            "ltv": None, "dti": None, "risk_score": 1.0, "risk_tier": "CRITICAL", "needs_review": True,
            "expect_investigation": True,
        },
    },

    # ---- evidence gathering: real HMDA cases with known discrepancies --- #
    {
        # data/documents/VA-000260: stated property $615,000 vs appraised
        # $530,600 (13.7% below stated) -- a real appraisal discrepancy.
        "id": "evidence_appraisal_discrepancy_va260",
        "category": "evidence_discrepancy",
        "application": {
            "application_id": "VA-000260", "loan_amount": 605000.0, "property_value": 615000.0,
            "income": 148000.0, "interest_rate": 6.125, "loan_term": 360.0,
            "debt_to_income": 46.0, "action_taken": "1",
        },
        "expected": {
            "ltv": 98.37, "dti": 46.0, "risk_score": 0.8667, "risk_tier": "CRITICAL", "needs_review": True,
            "expect_discrepancy_field": "property_value",
        },
    },
    {
        # data/documents/VA-001977: stated income $39,000 vs verified
        # $24,300 (37.7% below stated) -- a real income discrepancy.
        "id": "evidence_income_discrepancy_va1977",
        "category": "evidence_discrepancy",
        "application": {
            "application_id": "VA-001977", "loan_amount": 155000.0, "property_value": 165000.0,
            "income": 39000.0, "interest_rate": 6.25, "loan_term": 360.0,
            "debt_to_income": 41.0, "action_taken": "1",
        },
        "expected": {
            "ltv": 93.94, "dti": 41.0, "risk_score": 0.7, "risk_tier": "HIGH", "needs_review": True,
            "expect_discrepancy_field": "income",
        },
    },
    {
        # data/documents/VA-002938: stated property $355,000 vs appraised
        # $313,300 (11.7% below stated). Score sits exactly on the
        # MEDIUM/HIGH boundary (0.60) so this case also exercises the
        # investigate loop alongside evidence gathering.
        "id": "evidence_appraisal_discrepancy_va2938",
        "category": "evidence_discrepancy",
        "application": {
            "application_id": "VA-002938", "loan_amount": 285000.0, "property_value": 355000.0,
            "income": 83000.0, "interest_rate": 6.625, "loan_term": 360.0,
            "debt_to_income": 39.0, "action_taken": "1",
        },
        "expected": {
            "ltv": 80.28, "dti": 39.0, "risk_score": 0.6, "risk_tier": "HIGH", "needs_review": True,
            "expect_investigation": True,
            "expect_discrepancy_field": "property_value",
        },
    },
    {
        # data/documents/VA-001141: manifest discrepancy_type "none" --
        # both stated figures are within 5% of verified/appraised, so
        # evidence should be gathered but no discrepancy raised.
        "id": "evidence_no_discrepancy_va1141",
        "category": "evidence_clean",
        "application": {
            "application_id": "VA-001141", "loan_amount": 155000.0, "property_value": 195000.0,
            "income": 57000.0, "interest_rate": 7.375, "loan_term": 360.0,
            "debt_to_income": 33.0, "action_taken": "1",
        },
        "expected": {
            "ltv": 79.49, "dti": 33.0, "risk_score": 0.4, "risk_tier": "MEDIUM", "needs_review": False,
            "expect_no_discrepancy": True,
        },
    },
    {
        # data/documents/VA-002963: DTI-only evidence trigger (LTV is nowhere
        # near a boundary), manifest discrepancy_type "none".
        "id": "evidence_no_discrepancy_va2963",
        "category": "evidence_clean",
        "application": {
            "application_id": "VA-002963", "loan_amount": 405000.0, "property_value": 605000.0,
            "income": 158000.0, "interest_rate": 6.5, "loan_term": 360.0,
            "debt_to_income": 37.0, "action_taken": "1",
        },
        "expected": {
            "ltv": 66.94, "dti": 37.0, "risk_score": 0.5, "risk_tier": "MEDIUM", "needs_review": False,
            "expect_no_discrepancy": True,
        },
    },
]
