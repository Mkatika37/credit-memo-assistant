"""
Phase 14 Part 4 -- stop leaking exception details.

generate_memo's except block used to do `raise HTTPException(500,
detail=str(exc))`, returning whatever an internal failure's message
happened to say straight to the client. This forces a REAL internal
failure (not mocked -- pytest's monkeypatch only controls environment
state; app.llm.get_llm() really runs and really raises) and proves the
client only ever sees a generic message + a correlatable request_id, while
the real exception still gets logged server-side.
"""

from fastapi.testclient import TestClient

from conftest import AUTH_HEADERS
from app.main import app

client = TestClient(app, headers=AUTH_HEADERS)

VALID_PAYLOAD = {
    "application_id": "ERR-HANDLING-TEST",
    "loan_amount": 200000.0,
    "property_value": 300000.0,
    "income": 90000.0,
    "interest_rate": 5.0,
    "loan_term": 360.0,
    "debt_to_income": 25.0,
    "action_taken": "1",
}


def test_memo_endpoint_hides_internal_error_details(monkeypatch, caplog):
    # A clean, complete, non-borderline application routes straight to
    # draft_memo_node with no other LLM calls first -- so this is the only
    # thing that fails, and it fails for a real reason: get_llm() raises
    # ValueError(f"Unsupported LLM provider: {provider}") for a provider
    # name it doesn't recognize. That real message is exactly the kind of
    # internal detail that must never reach the client.
    monkeypatch.setenv("LLM_PROVIDER", "not-a-real-provider")

    with caplog.at_level("ERROR", logger="credit_memo.main"):
        r = client.post("/memo", json=VALID_PAYLOAD)

    assert r.status_code == 500
    body = r.json()

    # The client-facing message must be generic...
    assert "not-a-real-provider" not in body["detail"]
    assert "Unsupported LLM provider" not in body["detail"]
    assert "internal error" in body["detail"].lower()
    # ...but still correlatable to a specific request.
    assert "Reference ID:" in body["detail"]

    # The real error must still be logged server-side, not silently dropped.
    assert "Unsupported LLM provider: not-a-real-provider" in caplog.text


def test_memo_endpoint_succeeds_normally_once_provider_is_restored():
    # Sanity check: the failure above was environment-specific, not a
    # regression -- a real request right after still needs to work.
    r = client.post("/memo", json={**VALID_PAYLOAD, "application_id": "ERR-HANDLING-TEST-2"})
    assert r.status_code == 200
