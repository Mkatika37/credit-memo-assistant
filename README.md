# AI Credit Memo Assistant

An agentic AI system that automates the *drafting* of credit memos for mortgage
loan applications. An analyst (or the demo UI) submits a loan application; the
system computes credit metrics, checks them against lending policy, assesses
risk, and drafts a credit memo for a human underwriter to review.

**One-line purpose:** turn an hour of manual credit-memo assembly into a
reviewed draft in seconds.

## The honest scope

**What it does:**
- Ingests a mortgage loan application.
- Computes LTV, DTI, and a rule-based, explainable risk score/tier.
- Retrieves relevant lending policy via RAG (semantic search over
  `data/policies/`).
- Drafts a credit memo grounded in the computed facts and retrieved policy,
  with every claim tied to a cited policy ID.
- Routes HIGH/CRITICAL applications — and anything it can't resolve — to
  human review.

**What it does NOT do (and never claims to):**
- Make the final lending decision. **A human always decides.**
- Predict default probability with a trained ML model. That requires
  proprietary data this project doesn't have; risk scoring here is
  **rule-based and explainable**, not predictive.
- Use protected demographic attributes to influence a credit decision.

## The design rule that makes this defensible

**Deterministic math, agentic language.**

- Every financial calculation (LTV, DTI, risk score/tier) runs in plain,
  unit-tested Python — `app/metrics.py`. The LLM never computes or alters a
  number.
- The LLM's only jobs are (1) drafting memo prose from facts already computed,
  and (2) deciding *how to investigate* a borderline or incomplete case — which
  tool to reach for, whether to loop again — never deciding *what the numbers
  are*.
- If a risk factor is missing, the deterministic scorer treats it as
  maximum-risk (see `compute_risk_score`) rather than letting the LLM guess a
  value.

## What makes it genuinely agentic (not just an LLM workflow)

The base graph (`ingest → compute_metrics → retrieve_policy → assess_risk →
draft_memo → review_gate`) runs the same steps for every application — that's
a workflow, not an agent. On top of it, a **triage** node inspects each case
and decides the path:

- **Clean, complete, non-borderline** → straight to `draft_memo`.
- **Missing a required field, or a risk score within ±0.05 of a tier
  boundary** → routed to `investigate`, where the LLM reasons about the gap,
  proposes what evidence or compensating factors matter, and the case is
  re-triaged with that context.
- The re-assessment loop is **hard-capped at 2 iterations** — if the case is
  still unresolved after that, it stops looping, notes the case as
  unresolved, and drafts anyway. It never spins.

Three applications — clean, borderline, and missing-a-field — take
genuinely different paths through the graph and log a different `loop_count`.
See `tests/test_agent.py`.

## Architecture

```
UI (Streamlit)  →  API (FastAPI)  →  Agent (LangGraph)
                                        │
                    ingest → compute_metrics → retrieve_policy → assess_risk
                                        │
                                     triage ⇄ investigate   (bounded loop, max 2)
                                        │
                                   draft_memo → review_gate
```

- **`app/metrics.py`** — deterministic LTV/DTI/risk-score/tier. Pure
  functions, unit-tested, no I/O.
- **`app/rag.py`** — ChromaDB + `all-MiniLM-L6-v2` embeddings over
  `data/policies/`; semantic retrieval of the policies a memo cites.
- **`app/tools.py`** — the same operations exposed as MCP tools via FastMCP.
- **`app/llm.py`** — provider-configurable LLM client (Anthropic or OpenAI via
  `LLM_PROVIDER`). The only place that calls an LLM to draft memo prose.
- **`app/nodes.py` / `app/agent.py`** — the LangGraph nodes and the graph
  itself, including the triage/investigate loop.
- **`app/db.py`** — SQLite audit trail (LEND-007), the scored portfolio
  (Phase 11.1), and per-request observability metrics (Phase 13 Part C) —
  three tables, all *storage*, nothing the agent reasons over.
- **`app/guardrails.py`** — input/output guardrails (Phase 13 Part B); see
  "Production concerns" below.
- **`app/observability.py`** — per-node timing, LLM token/cost tracking
  (Phase 13 Part C); see "Production concerns" below.
- **`app/main.py`** — FastAPI surface: `GET /`, `POST /memo`, `GET /memos`,
  `GET /memos/{request_id}`, `GET /portfolio`, `GET /policy-thresholds`,
  `POST /policy-impact`, `GET /metrics`, plus the deterministic
  `GET /metrics/{loan_amount}/{property_value}/{dti}/{rate}` preview.
- **`eval/`** — the evaluation suite (Phase 13 Part A); see "Production
  concerns" below.
- **`frontend/`** — the multipage Streamlit demo UI (Phase 12). Contains
  **no credit logic** — it only calls the API and renders the response.

## Production concerns (Phase 13)

Three additions that push this from "demo that works" toward "system you
could actually operate" — real, working versions of the concerns that
matter most, not a full enterprise platform. See
`credit-memo-docs/PHASE13_PRODUCTION_HARDENING.md` for the original scope.

**Evaluation** — `eval/`, run with `python -m eval.run`. A 20-case golden
dataset (clean, borderline-score, missing-field, and real HMDA
evidence-discrepancy applications) scored against expected LTV/DTI/tier/
review-flag values computed independently from `app/metrics.py`. Checks
metric correctness, RAG policy-retrieval hit rate, citation validity (no
hallucinated `LEND-XXX` IDs), a grounding check (every number in the memo
must trace back to a computed fact — catches invented numbers), the
bounded investigation-loop cap, and evidence-discrepancy handling. Citation
validity and grounding are safety-critical and expected at 100%.

**Guardrails** — `app/guardrails.py`, wired into `POST /memo`. Input
guardrails run before the agent is invoked at all: reject malformed/
out-of-range loan fields (negative amounts, zero income, impossible
ratios), reject requests carrying protected-characteristic fields
(LEND-006), block prompt-injection patterns in free-text fields. Output
guardrails run on the drafted memo before it's ever saved or returned:
reject hallucinated policy citations and ungrounded numbers (the same
check the eval uses — one shared implementation, not two that could
drift), reject protected-attribute language, and repair a missing
human-review disclaimer by appending it verbatim (safe to auto-fix;
citations/numbers are not, so those reject rather than guess).
`tests/test_guardrails.py` covers all of it.

**Observability** — `app/observability.py` and `GET /metrics`. Every graph
node is timed (`stage_timings`, per node — loop nodes like `investigate`
accumulate multiple samples per request); every LLM call's real token
usage is captured and turned into an estimated cost. Each `POST /memo`
response includes an `observability` block (per-stage latency, tokens,
cost for that request); `GET /metrics` aggregates recent requests into
per-stage p50/p95 latency, average tokens/request, and average cost/request
— all from a `request_metrics` SQLite table, no synthetic data. The one
demonstrated optimization: `draft_memo_node` sends the LLM only the
computed facts a memo needs (dropping the raw `application_id` and
uninterpreted HMDA `action_taken` code, omitting empty investigation/
evidence keys instead of always sending `[]`) — a real, API-measured ~9%
prompt-token reduction on the common clean-application path
(`python -m scripts.token_optimization_demo`). The retrieved policy text
itself is deliberately *not* trimmed, since that's what grounds the
citations the guardrails and eval both check.

## Security & Governance (Phase 14)

Where Phase 13 made this a system you could operate, Phase 14 makes it one
you could put in front of real requests and real reviewers. See
`credit-memo-docs/PHASE14_HARDENING.md` for the original scope, and
`docs/governance/` for the write-ups below.

**Guardrail parity** — `POST /policy-impact` now runs the same input/output
guardrail pipeline as `POST /memo` (Part 1); previously it was unguarded
while `/memo` was not.

**Rate limiting** — per-IP limits via `slowapi`: 60/minute default across
the API, 10/minute on the two LLM-backed endpoints specifically (Part 2).
In-memory and single-process; a multi-instance deployment would need a
shared backend (e.g. Redis) for the limit to hold across instances.

**Authentication** — `POST /memo` and `POST /policy-impact` require an
`X-API-Key` header, checked with a constant-time comparison
(`secrets.compare_digest`) and **fail-closed** if `API_KEY` isn't
configured (Part 3). Read endpoints are unauthenticated by design — see
Out-of-Scope Uses in `docs/governance/MODEL_CARD.md`.

**Error handling & container hardening** — internal exceptions are logged
server-side with a traceback and returned to the client as a generic
message plus a `request_id` for correlation, never a raw stack trace
(Part 4). The Docker image runs as a dedicated non-root user (Part 4).

**Dependency hygiene** — every package in `requirements.txt` is pinned to
an exact version extracted from a real install, not left floating
(Part 5); pinned versions were checked against known CVEs as part of the
Phase 14 security audit.

**Hybrid retrieval + provenance** — policy retrieval fuses semantic
(ChromaDB) and lexical (BM25) search via reciprocal rank fusion (Part 6),
and every retrieved chunk carries a content hash so each memo's citations
are traceable to the exact policy text version that grounded them,
persisted in the audit trail (Part 7).

**Async throughput** — the agent graph and API routes run on LangGraph's
async API end-to-end, verified with a real concurrent-request timing test,
not just an `async`/`await` syntax change (Part 8).

**Governance documentation** — `docs/governance/MODEL_CARD.md` (intended
use, out-of-scope uses, known limitations, accountability — framed as
aligned with the NIST AI RMF, not "compliant with" it),
`docs/governance/RISK_REGISTER.md` (ten identified risks with honest
likelihood/impact and what's mitigated vs. still open), and
`docs/governance/FAIRNESS_TEST.md` (`python -m eval.fairness` — proves,
with real executions, that protected characteristics have no path to
influence a score, tier, or memo) (Part 9).

## Running it

### Locally

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in LLM_PROVIDER + the matching API key

uvicorn app.main:app --reload            # API on http://localhost:8000
streamlit run frontend/app.py            # UI on http://localhost:8501 (needs the API running)
```

### Tests

```bash
pytest tests/
```

Covers deterministic metrics (all tier boundaries + missing-value cases),
RAG retrieval, the agentic triage/investigate/loop behavior (three
genuinely-diverging paths), the full API surface, and the guardrails layer
(malformed/injection input rejected, hallucinated citations and ungrounded
numbers caught, missing disclaimer repaired). Run `python -m eval.run`
separately for the scored agent-quality report (Phase 13 Part A) — it's an
evaluation harness against known-correct outcomes, not a pass/fail unit
test.

### Docker

```bash
docker build -t credit-memo-assistant .
docker run --rm -p 8000:8000 --env-file .env credit-memo-assistant
```

The container serves the FastAPI backend only; run the Streamlit UI locally
against it (set `API_URL=http://localhost:8000`) if you want the demo
surface too. The SQLite audit trail (`data/credit_memo.db`) lives inside the
container's filesystem, so it resets on `docker rm`; mount a volume
(`-v $(pwd)/data:/app/data`) if you want it to survive restarts.

## The human-in-the-loop boundary

Every HIGH or CRITICAL risk tier is flagged (`needs_review: true`) and the UI
shows a visible "flagged for human underwriter review" banner. The memo is
always a *draft for review*, never a decision — the system does not, and is
not designed to, approve or deny a loan.
