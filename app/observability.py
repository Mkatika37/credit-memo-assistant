"""
Phase 13 Part C -- observability: per-node timing, LLM token/cost tracking,
and the percentile math GET /metrics reports.

Deliberately small (PHASE13_PRODUCTION_HARDENING.md's own scope note): this
is real per-request instrumentation persisted to SQLite (app/db.py's
request_metrics table), not a tracing/metrics platform.
"""

import asyncio
import functools
import time
from typing import Any, Callable, Dict, List, Optional

# Illustrative $/1M-token rates, not live billing data -- swap in real
# pricing if this were wired to an actual billing feed. Keyed by a
# substring of the model name so any gpt-4*/claude* variant this project's
# two supported providers might report resolves to a rate.
_COST_PER_MILLION_TOKENS = {
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4": {"input": 2.50, "output": 10.00},
    "claude-3-5-sonnet": {"input": 3.00, "output": 15.00},
    "claude": {"input": 3.00, "output": 15.00},
}
_DEFAULT_RATE = {"input": 3.00, "output": 15.00}


def _rate_for_model(model_name: Optional[str]) -> Dict[str, float]:
    if not model_name:
        return _DEFAULT_RATE
    lowered = model_name.lower()
    for key, rate in _COST_PER_MILLION_TOKENS.items():
        if key in lowered:
            return rate
    return _DEFAULT_RATE


def estimate_cost_usd(model_name: Optional[str], prompt_tokens: int, completion_tokens: int) -> float:
    rate = _rate_for_model(model_name)
    cost = (prompt_tokens / 1_000_000) * rate["input"] + (completion_tokens / 1_000_000) * rate["output"]
    return round(cost, 6)


def extract_usage(response: Any) -> Dict[str, Any]:
    """
    Pull {prompt_tokens, completion_tokens, total_tokens, model} out of a
    langchain AIMessage, whichever of the two providers this project
    supports produced it. `usage_metadata` is the unified attribute both
    langchain-openai and langchain-anthropic populate; response_metadata's
    'token_usage' is the older OpenAI-specific fallback.
    """
    meta = getattr(response, "response_metadata", None) or {}
    model_name = meta.get("model_name") or meta.get("model")

    usage = getattr(response, "usage_metadata", None)
    if usage:
        return {
            "prompt_tokens": usage.get("input_tokens", 0),
            "completion_tokens": usage.get("output_tokens", 0),
            "total_tokens": usage.get("total_tokens", 0),
            "model": model_name,
        }

    token_usage = meta.get("token_usage") or {}
    return {
        "prompt_tokens": token_usage.get("prompt_tokens", 0),
        "completion_tokens": token_usage.get("completion_tokens", 0),
        "total_tokens": token_usage.get("total_tokens", 0),
        "model": model_name,
    }


def record_llm_call(node_name: str, response: Any) -> Dict[str, Any]:
    """Build the {node, tokens..., estimated_cost_usd} entry appended to state["llm_usage"]."""
    usage = extract_usage(response)
    cost = estimate_cost_usd(usage["model"], usage["prompt_tokens"], usage["completion_tokens"])
    return {"node": node_name, "estimated_cost_usd": cost, **usage}


def _merge_stage_timing(state: dict, node_name: str, elapsed_ms: float, result: dict) -> dict:
    timings = {k: list(v) for k, v in (state.get("stage_timings") or {}).items()}
    timings.setdefault(node_name, []).append(elapsed_ms)
    result = dict(result)
    result["stage_timings"] = timings
    return result


def instrument_node(node_name: str) -> Callable:
    """
    Wraps a LangGraph node function to record its wall-clock duration into
    state["stage_timings"][node_name] (a list -- loop nodes like
    compute_metrics/triage/investigate can run more than once per request,
    so each pass appends rather than overwrites).

    Phase 14 Part 8: the graph now mixes plain sync node functions
    (deterministic, no I/O to wait on) with async ones (investigate,
    gather_evidence, draft_memo -- the LLM calls). This wraps whichever kind
    it's given with a matching sync-or-async wrapper, sharing the same
    timing logic (_merge_stage_timing) either way, so app/agent.py doesn't
    need to know or care which nodes are which.
    """
    def decorator(fn: Callable) -> Callable:
        if asyncio.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def async_wrapper(state: dict) -> dict:
                t0 = time.perf_counter()
                result = await fn(state) or {}
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
                return _merge_stage_timing(state, node_name, elapsed_ms, result)
            return async_wrapper

        @functools.wraps(fn)
        def sync_wrapper(state: dict) -> dict:
            t0 = time.perf_counter()
            result = fn(state) or {}
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
            return _merge_stage_timing(state, node_name, elapsed_ms, result)
        return sync_wrapper
    return decorator


def percentile(values: List[float], pct: float) -> float:
    """Nearest-rank percentile over an in-memory sample -- no numpy dependency."""
    if not values:
        return 0.0
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1))))
    return round(ordered[k], 2)
