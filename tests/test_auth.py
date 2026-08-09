"""
Phase 14 Part 3 -- API-key auth on the two LLM-backed endpoints.

Three separate TestClient instances (rather than overriding a header per
call) because httpx merges per-request headers into a client's defaults
instead of replacing them -- there's no clean way to "unset" a default
X-API-Key on a single call, so an authenticated client can't also stand in
for the unauthenticated case.

Payloads are deliberately guardrail-rejected (same trick as
test_rate_limiting.py) so a call that gets PAST auth still doesn't cost a
real LLM call -- it lets these tests prove the layering is right (auth
runs before the guardrail: a valid key still gets a 400 from the guardrail,
not a 401) without needing an expensive real request to do it. The existing
real 200-response tests in test_api.py (now sent with a valid key via
conftest.AUTH_HEADERS) are what prove a fully valid, authenticated request
still succeeds end-to-end.
"""

from fastapi.testclient import TestClient

from conftest import AUTH_HEADERS
from app.main import app

authed_client = TestClient(app, headers=AUTH_HEADERS)
unauthed_client = TestClient(app)
wrong_key_client = TestClient(app, headers={"X-API-Key": "definitely-the-wrong-key"})

REJECTED_MEMO_PAYLOAD = {"loan_amount": -1.0}
REJECTED_POLICY_IMPACT_PAYLOAD = {"changes": {"dti_qm_limit": 1_000_000.0}}


def test_memo_endpoint_rejects_missing_key():
    r = unauthed_client.post("/memo", json=REJECTED_MEMO_PAYLOAD)
    assert r.status_code == 401


def test_memo_endpoint_rejects_invalid_key():
    r = wrong_key_client.post("/memo", json=REJECTED_MEMO_PAYLOAD)
    assert r.status_code == 401


def test_memo_endpoint_valid_key_reaches_the_guardrail():
    # A valid key must pass auth and reach the (next-layer) input guardrail,
    # which then rejects this specific payload for its own reason -- 400,
    # not 401. Proves auth runs first without costing a real LLM call.
    r = authed_client.post("/memo", json=REJECTED_MEMO_PAYLOAD)
    assert r.status_code == 400
    assert r.json()["detail"]["guardrail"] == "input"


def test_policy_impact_endpoint_rejects_missing_key():
    r = unauthed_client.post("/policy-impact", json=REJECTED_POLICY_IMPACT_PAYLOAD)
    assert r.status_code == 401


def test_policy_impact_endpoint_rejects_invalid_key():
    r = wrong_key_client.post("/policy-impact", json=REJECTED_POLICY_IMPACT_PAYLOAD)
    assert r.status_code == 401


def test_policy_impact_endpoint_valid_key_reaches_the_guardrail():
    r = authed_client.post("/policy-impact", json=REJECTED_POLICY_IMPACT_PAYLOAD)
    assert r.status_code == 400
    assert r.json()["detail"]["guardrail"] == "input"


def test_unprotected_endpoints_do_not_require_a_key():
    # Only the two LLM-backed endpoints are in scope for Phase 14 Part 3 --
    # read-only/deterministic routes stay open.
    r = unauthed_client.get("/")
    assert r.status_code == 200
    r = unauthed_client.get("/portfolio")
    assert r.status_code == 200
