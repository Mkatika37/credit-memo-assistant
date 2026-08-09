"""
Phase 14 Part 2 -- rate limiting.

app.main wires a slowapi Limiter with a 60/minute default (app-wide, via
SlowAPIMiddleware) and a tighter 10/minute limit on each of the two
LLM-backed endpoints (POST /memo, POST /policy-impact) individually, since
each of those calls costs real money and takes several seconds -- an
explicit per-route limit replaces the default for that route rather than
stacking with it.

The Limiter's in-memory storage is a module-level singleton shared across
the whole pytest process, so every test here resets it before and after --
without that, exhausting the bucket in one test would leak into whichever
test (in this file or another) hits the same endpoint next.

Payloads are deliberately guardrail-rejected (malformed loan_amount / an
oversized policy threshold) so each call is fast and free -- the limiter
wraps the whole route, so a 400 from the guardrail still consumes a slot,
same as a real 200 would, which is exactly what lets this test prove the
limit without burning real LLM calls.
"""

from fastapi.testclient import TestClient

from conftest import AUTH_HEADERS
from app.main import app, limiter

# Phase 14 Part 3: POST /memo and POST /policy-impact require a valid
# X-API-Key now; pre-authenticated so this file keeps testing rate limiting
# specifically, not auth (that's tests/test_auth.py).
client = TestClient(app, headers=AUTH_HEADERS)

REJECTED_MEMO_PAYLOAD = {"loan_amount": -1.0}
REJECTED_POLICY_IMPACT_PAYLOAD = {"changes": {"dti_qm_limit": 1_000_000.0}}


def test_memo_endpoint_allows_calls_under_the_limit():
    limiter.reset()
    try:
        for _ in range(5):
            r = client.post("/memo", json=REJECTED_MEMO_PAYLOAD)
            assert r.status_code == 400  # guardrail-rejected, not rate-limited
    finally:
        limiter.reset()


def test_memo_endpoint_returns_429_once_limit_exceeded():
    limiter.reset()
    try:
        for _ in range(10):
            r = client.post("/memo", json=REJECTED_MEMO_PAYLOAD)
            assert r.status_code == 400
        r = client.post("/memo", json=REJECTED_MEMO_PAYLOAD)
        assert r.status_code == 429
        assert "rate limit" in r.json()["error"].lower()
    finally:
        limiter.reset()


def test_policy_impact_endpoint_returns_429_once_limit_exceeded():
    limiter.reset()
    try:
        for _ in range(10):
            r = client.post("/policy-impact", json=REJECTED_POLICY_IMPACT_PAYLOAD)
            assert r.status_code == 400
        r = client.post("/policy-impact", json=REJECTED_POLICY_IMPACT_PAYLOAD)
        assert r.status_code == 429
        assert "rate limit" in r.json()["error"].lower()
    finally:
        limiter.reset()


def test_memo_and_policy_impact_limits_are_independent():
    """Exhausting /memo's bucket must not affect /policy-impact's -- separate routes, separate buckets."""
    limiter.reset()
    try:
        for _ in range(10):
            client.post("/memo", json=REJECTED_MEMO_PAYLOAD)
        r = client.post("/memo", json=REJECTED_MEMO_PAYLOAD)
        assert r.status_code == 429

        r = client.post("/policy-impact", json=REJECTED_POLICY_IMPACT_PAYLOAD)
        assert r.status_code == 400  # not yet limited -- its own bucket
    finally:
        limiter.reset()


def test_health_endpoint_uses_the_generous_default_not_the_llm_limit():
    """GET / has no per-route decorator, so it falls under the 60/minute default, not 10/minute."""
    limiter.reset()
    try:
        for _ in range(15):
            r = client.get("/")
            assert r.status_code == 200
    finally:
        limiter.reset()
