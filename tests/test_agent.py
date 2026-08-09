import asyncio

from app.agent import app_graph
from app.models import LoanApplication


def _invoke(state: dict) -> dict:
    """
    Phase 14 Part 8: the graph's LLM-calling nodes are async now, so
    app_graph.invoke() (sync) no longer works -- this is the plain,
    dependency-free way to call async code from a sync test function
    without pulling in pytest-asyncio for what's otherwise an ordinary test.
    """
    return asyncio.run(app_graph.ainvoke(state))


def _initial_state(app: LoanApplication) -> dict:
    return {
        "application": app,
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


def test_clean_application_skips_investigation():
    # LTV 85 (0.5), DTI 40 (0.5), rate 5.0 (0.5) -> score 0.5, not near a
    # 0.30/0.60/0.80 boundary, all fields present -> straight to draft_memo.
    app = LoanApplication(
        loan_amount=340000.0,
        property_value=400000.0,
        income=120000.0,
        interest_rate=5.0,
        loan_term=360,
        debt_to_income=40.0,
        action_taken="1",
    )
    result = _invoke(_initial_state(app))

    assert result["loop_count"] == 0
    assert result["needs_investigation"] is False
    assert result["missing_fields"] == []
    assert result["investigation_notes"] == []
    assert result["memo"]


def test_borderline_score_triggers_investigation():
    # LTV 75 (0.2), DTI 34 (0.2), rate 5.9 (0.5) -> score 0.30, borderline to
    # the LOW/MEDIUM boundary. All fields present, so the trigger is purely
    # the borderline score, not a missing field.
    app = LoanApplication(
        loan_amount=300000.0,
        property_value=400000.0,
        income=105000.0,
        interest_rate=5.9,
        loan_term=360,
        debt_to_income=34.0,
        action_taken="1",
    )
    result = _invoke(_initial_state(app))

    assert 1 <= result["loop_count"] <= 2
    assert result["missing_fields"] == []
    assert len(result["investigation_notes"]) > 0
    assert any("borderline" in n.lower() for n in result["investigation_notes"])
    assert result["memo"]


def test_missing_field_triggers_investigation_and_caps_loop():
    # property_value missing -> LTV can't be computed -> triage flags the gap
    # regardless of score. DTI 30 / rate 3.5 keep the score away from any
    # boundary so the loop is driven only by the missing field.
    app = LoanApplication(
        loan_amount=300000.0,
        property_value=None,
        income=105000.0,
        interest_rate=3.5,
        loan_term=360,
        debt_to_income=30.0,
        action_taken="1",
    )
    result = _invoke(_initial_state(app))

    assert 1 <= result["loop_count"] <= 2
    assert "property_value" in result["missing_fields"]
    assert len(result["investigation_notes"]) > 0
    assert result["memo"]


def test_paths_genuinely_differ():
    clean = LoanApplication(
        loan_amount=340000.0,
        property_value=400000.0,
        income=120000.0,
        interest_rate=5.0,
        loan_term=360,
        debt_to_income=40.0,
        action_taken="1",
    )
    missing = LoanApplication(
        loan_amount=300000.0,
        property_value=None,
        income=105000.0,
        interest_rate=3.5,
        loan_term=360,
        debt_to_income=30.0,
        action_taken="1",
    )

    clean_result = _invoke(_initial_state(clean))
    missing_result = _invoke(_initial_state(missing))

    # The whole point of Phase 6.5: these two cases must take different paths.
    assert clean_result["loop_count"] != missing_result["loop_count"]
    assert clean_result["needs_investigation"] != missing_result["needs_investigation"] or (
        clean_result["missing_fields"] != missing_result["missing_fields"]
    )
