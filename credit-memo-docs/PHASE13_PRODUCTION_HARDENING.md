# PHASE13_PRODUCTION_HARDENING.md — Eval, Guardrails, Observability

> **Agent: this is Phase 13, built after Phases 10–12 work. It adds three
> production concerns that make the project a real AI engineering system, not
> just a demo: (A) an evaluation suite, (B) an explicit guardrails layer, and
> (C) latency + token instrumentation. All PROJECT_SPEC.md rules still hold.**

## Why this phase

A working agent isn't enough for production. You must be able to answer:
"How do you know it's good?" (evaluation), "How do you stop it doing something
bad?" (guardrails), and "How fast / how expensive is it?" (observability). This
phase builds real, demonstrable answers to all three.

Keep it tight and real — no padding. Each part must actually work and be
measurable, not decorative.

---

## PART A — Evaluation suite (LLM / RAG eval)

### Goal
A repeatable way to measure whether the agent is doing its job correctly, run
like a test suite. This is the highest-value addition.

### Build
Create `eval/` with:
- **A golden dataset** — a curated set of ~15–25 loan applications with KNOWN
  expected outcomes: expected risk tier, expected policies that should be cited,
  whether it should be flagged for review, and (for evidence cases) the expected
  discrepancy handling.
- **An eval runner** that runs each case through the agent and scores:
  - **Metric correctness** — computed LTV/DTI/tier match expected (deterministic,
    should be 100%).
  - **Policy retrieval accuracy** — did RAG retrieve the expected policy? (hit rate)
  - **Citation validity** — every policy the memo cites is a real LEND-XXX that
    exists (no hallucinated citations).
  - **No-invented-numbers check** — every number in the memo appears in the
    computed facts (grounding check).
  - **Review-flag correctness** — HIGH/CRITICAL correctly flagged.
  - **Refusal/handling** — missing-data cases handled correctly (not guessed).
- **A scored report** — prints pass rates per metric and an overall score.

### Key point
The eval measures the AGENT, using deterministic ground truth where possible.
The "no invented numbers" and "citation validity" checks are the ones that
prove the LLM isn't hallucinating — those are the impressive ones.

### Done when
`python -m eval.run` produces a scored report; grounding and citation-validity
score is measurable (aim for 100% on those — they're safety-critical).

---

## PART B — Explicit guardrails layer

### Goal
A named, testable layer that validates inputs before processing and outputs
before returning. You have pieces scattered; this consolidates them into one
explicit guardrail module you can point to.

### Build
Create `app/guardrails.py` with:

**Input guardrails** (before the agent runs):
- Reject malformed/out-of-range inputs (negative loan amount, income = 0,
  impossible ratios).
- Reject/deny obviously adversarial input (e.g. attempts to inject instructions
  via a text field).
- Enforce that no demographic fields are present in the request.

**Output guardrails** (before returning the memo):
- Verify every cited policy ID actually exists (no hallucinated citations).
- Verify every number in the memo traces to a computed fact (grounding).
- Verify the human-review disclaimer is present (append if missing —
  compliance-critical).
- Verify no protected-attribute language appears in the memo.

On a guardrail failure: reject cleanly with a reason, or repair (e.g. append the
missing disclaimer) — never return an unsafe output.

### Wire it in
The API calls input guardrails before the agent, output guardrails after. A
failed guardrail returns a clear error or the repaired output, and is logged.

### Done when
`tests/test_guardrails.py` passes: bad inputs are rejected, hallucinated
citations are caught, missing disclaimer is repaired, injection attempts blocked.

---

## PART C — Latency + token instrumentation (observability)

### Goal
Measure how long each stage takes and how many tokens each request uses, so you
can quote real performance numbers and identify bottlenecks.

### Build
- **Timing** — wrap each agent node (compute, retrieve, LLM draft, guardrails)
  to record its duration. Record total request latency.
- **Token counting** — capture prompt + completion tokens per LLM call (from the
  API response usage). Record tokens per request and estimated cost.
- **A metrics summary** — expose a `/metrics` endpoint or a log line per request:
  per-stage latency (p50/p95 over recent requests), avg tokens/request, avg cost.
- **One optimization, demonstrated** — trim the LLM prompt to send only the
  computed facts (not raw data), and show the token reduction before/after.

### Done when
Each request logs per-stage latency and token usage; `/metrics` (or a summary)
shows p50/p95 latency and avg tokens/cost; the prompt-trimming optimization
shows a measurable token drop.

---

## What this earns you (interview answers)

- **"How do you evaluate your agent?"** → "An eval suite with a golden dataset
  scoring metric correctness, retrieval accuracy, citation validity, and a
  grounding check that catches invented numbers — run like tests."
- **"What are your guardrails?"** → "An explicit input/output guardrail layer:
  input validation and injection blocking before, and citation-validity,
  grounding, and mandatory-disclaimer checks after."
- **"How fast / expensive is it?"** → "Instrumented per-stage latency and token
  usage; p95 is X ms, ~Y tokens/request; I trimmed the prompt to computed facts
  only, cutting tokens Z%."

All three are real, demonstrable, and true. Don't overclaim beyond what you built.

## Honest scope note

This is production *hardening*, not a full production platform. You're not
building an enterprise LLM gateway or a full observability stack — you're adding
real, working versions of the three concerns that matter most and that you can
demo. Say exactly that.
