from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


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

    # The audit trail (LEND-007): this memo must be reconstructable afterward.
    request_id = body["request_id"]
    hist = client.get(f"/memos/{request_id}")
    assert hist.status_code == 200
    record = hist.json()
    assert record["request_id"] == request_id
    assert record["risk_tier"] == "MEDIUM"
    assert record["memo"] == body["memo"]
    assert record["policies"] == body["audit"]["policies"]

    listing = client.get("/memos", params={"limit": 5})
    assert listing.status_code == 200
    assert any(item["request_id"] == request_id for item in listing.json())


def test_memo_history_404_for_unknown_id():
    r = client.get("/memos/does-not-exist")
    assert r.status_code == 404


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
