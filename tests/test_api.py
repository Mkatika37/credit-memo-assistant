from fastapi.testclient import TestClient
from conftest import AUTH_HEADERS
from app.main import app
from scripts.build_portfolio import build

# Phase 14 Part 3: POST /memo and POST /policy-impact require a valid
# X-API-Key now; auth-specific behavior (missing/invalid key) is covered in
# tests/test_auth.py -- everything here uses a valid key so it keeps
# exercising what it always exercised.
client = TestClient(app, headers=AUTH_HEADERS)


def test_health_check():
    r = client.get("/")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"


def test_quick_metrics_is_pure_math():
    # LTV = 300000/400000*100 = 75, DTI=30, rate=3.5 -> weights (0.2,0.2,0.2) -> score 0.2 -> LOW
    r = client.get("/metrics/300000/400000/30/3.5")
    assert r.status_code == 200
    body = r.json()
    assert body["ltv"] == 75.0
    assert body["dti"] == 30.0
    assert abs(body["risk_score"] - 0.2) < 1e-5
    assert body["risk_tier"] == "LOW"


def test_memo_endpoint_medium_risk_no_review():
    # LTV 85 (0.5), DTI 40 (0.5), rate 5.0 (0.5) -> score 0.5 -> MEDIUM, not
    # borderline and no missing fields, so this should skip investigation.
    payload = {
        "loan_amount": 340000.0,
        "property_value": 400000.0,
        "income": 120000.0,
        "interest_rate": 5.0,
        "loan_term": 360,
        "debt_to_income": 40.0,
        "action_taken": "1",
    }
    r = client.post("/memo", json=payload)
    assert r.status_code == 200
    body = r.json()

    assert body["risk_tier"] == "MEDIUM"
    assert body["needs_review"] is False
    assert body["needs_investigation_triggered"] is False
    assert body["memo"]
    assert body["audit"]["policies"]
    assert any("LEND-" in p for p in body["audit"]["policies"])

    # Phase 14 Part 7: which exact chunk version (id + SHA-256 content hash)
    # grounded each cited policy -- one provenance entry per cited policy ID.
    provenance = body["audit"]["policy_provenance"]
    assert provenance
    cited_ids = {policy_str.split("]")[0].lstrip("[") for policy_str in body["audit"]["policies"]}
    assert {p["id"] for p in provenance} == cited_ids
    assert all(len(p["chunk_hash"]) == 64 for p in provenance)  # SHA-256 hex digest

    # The audit trail (LEND-007): this memo must be reconstructable afterward.
    request_id = body["request_id"]
    hist = client.get(f"/memos/{request_id}")
    assert hist.status_code == 200
    record = hist.json()
    assert record["request_id"] == request_id
    assert record["risk_tier"] == "MEDIUM"
    assert record["memo"] == body["memo"]
    assert record["policies"] == body["audit"]["policies"]
    assert record["policy_provenance"] == provenance

    listing = client.get("/memos", params={"limit": 5})
    assert listing.status_code == 200
    assert any(item["request_id"] == request_id for item in listing.json())


def test_memo_history_404_for_unknown_id():
    r = client.get("/memos/does-not-exist")
    assert r.status_code == 404


def test_portfolio_endpoint_returns_summary_and_loans():
    build()  # make sure the "current book" exists for this test run
    r = client.get("/portfolio")
    assert r.status_code == 200
    body = r.json()

    assert body["summary"]["total_loans"] == len(body["loans"])
    assert body["summary"]["total_loans"] > 0
    assert body["summary"]["total_exposure"] > 0
    assert sum(body["summary"]["tier_counts"].values()) == body["summary"]["total_loans"]
    assert set(body["summary"]["tier_counts"]) <= {"LOW", "MEDIUM", "HIGH", "CRITICAL"}

    loan = body["loans"][0]
    assert loan["tier"] in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
    assert loan["loan_amount"] > 0


def test_policy_thresholds_endpoint():
    r = client.get("/policy-thresholds")
    assert r.status_code == 200
    body = r.json()
    assert body["default_policy"]["dti_boundaries"] == [36.0, 43.0, 50.0]
    assert body["default_policy"]["ltv_boundaries"] == [80.0, 90.0, 95.0]
    assert "dti_qm_limit" in body["named_thresholds"]
    assert "ltv_high_risk_threshold" in body["named_thresholds"]


def test_policy_impact_endpoint_with_structured_changes():
    # No LLM parsing needed -- exercises the deterministic simulate/summarize
    # path directly, the same path UI sliders would use.
    r = client.post("/policy-impact", json={"changes": {"dti_qm_limit": 40.0}})
    assert r.status_code == 200
    body = r.json()

    assert body["policy_change"] == {"dti_qm_limit": 40.0}
    assert len(body["results"]) > 0
    assert body["summary"]["loans_newly_flagged"] > 0
    # Every newly-flagged loan's DTI must sit in the (40, 43] band this
    # specific change touched -- the deterministic proof from Phase 11 Part B.
    newly_flagged = [r for r in body["results"] if r["newly_flagged"]]
    assert all(40.0 < r["dti"] <= 43.0 for r in newly_flagged)
    assert body["report"]


def test_policy_impact_endpoint_rejects_unknown_threshold():
    r = client.post("/policy-impact", json={"changes": {"not_a_real_threshold": 1.0}})
    assert r.status_code == 400


def test_policy_impact_endpoint_requires_instruction_or_changes():
    r = client.post("/policy-impact", json={})
    assert r.status_code == 400


def test_memo_endpoint_critical_risk_flags_review():
    # LTV 96 (1.0), DTI 51 (1.0), rate 8.5 (1.0) -> score 1.0 -> CRITICAL -> human review required.
    payload = {
        "loan_amount": 480000.0,
        "property_value": 500000.0,
        "income": 60000.0,
        "interest_rate": 8.5,
        "loan_term": 360,
        "debt_to_income": 51.0,
        "action_taken": "1",
    }
    r = client.post("/memo", json=payload)
    assert r.status_code == 200
    body = r.json()

    assert body["risk_tier"] == "CRITICAL"
    assert body["needs_review"] is True
    assert body["memo"]
