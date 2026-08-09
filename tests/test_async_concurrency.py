"""
Phase 14 Part 8 -- proof, not just syntax: concurrent LLM-backed requests
must genuinely overlap in wall-clock time, not queue up behind each other.

This is the actual claim PHASE14_HARDENING.md asks to be honest about:
async here improves throughput under concurrency, not the latency of any
single request -- one request still waits the same real time for the LLM
to respond. What changes is that N concurrent requests no longer each
occupy a worker thread for their whole duration; the event loop is free to
run them together. This test measures that directly against real API
calls rather than asserting it from the diff alone.
"""

import asyncio
import time

import httpx

from conftest import AUTH_HEADERS
from app.main import app

VALID_PAYLOAD = {
    "loan_amount": 240000.0,
    "property_value": 400000.0,
    "income": 100000.0,
    "interest_rate": 3.5,
    "loan_term": 360.0,
    "debt_to_income": 25.0,
    "action_taken": "1",
}


async def _fire_concurrent_memo_requests(n: int):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=AUTH_HEADERS) as client:
        t0 = time.perf_counter()
        responses = await asyncio.gather(*[
            client.post(
                "/memo",
                json={**VALID_PAYLOAD, "application_id": f"CONCURRENCY-TEST-{i}"},
                timeout=60.0,
            )
            for i in range(n)
        ])
        elapsed_s = time.perf_counter() - t0
    return responses, elapsed_s


def test_concurrent_memo_requests_overlap_in_wall_clock_time():
    n = 3
    responses, elapsed_s = asyncio.run(_fire_concurrent_memo_requests(n))

    for r in responses:
        assert r.status_code == 200

    # Ground truth for how long ONE call actually took, read from each
    # response's own real observability data rather than an assumed
    # baseline -- draft_memo alone is a real multi-second LLM round-trip.
    per_call_s = [r.json()["observability"]["total_ms"] / 1000 for r in responses]
    slowest_single_call_s = max(per_call_s)

    # If these had run fully sequentially (the old behavior under a busy
    # threadpool), elapsed would be roughly sum(per_call_s) -- n times a
    # single call. Genuine overlap means elapsed stays close to just the
    # slowest one. 1.5x is a generous margin against real LLM latency
    # variance while still being far short of what n sequential calls
    # would cost (with n=3, sequential would need roughly 3x, not 1.5x).
    budget_s = slowest_single_call_s * 1.5
    assert elapsed_s < budget_s, (
        f"{n} concurrent /memo requests took {elapsed_s:.1f}s wall-clock, not "
        f"meaningfully less than the {budget_s:.1f}s budget (slowest single call "
        f"was {slowest_single_call_s:.1f}s) -- requests do not appear to be "
        "overlapping, which is the whole point of Phase 14 Part 8."
    )
