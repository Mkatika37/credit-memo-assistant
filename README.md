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
- **`app/db.py`** — SQLite audit trail (LEND-007). Every drafted memo is
  persisted (inputs, metrics, risk tier, cited policies, investigation
  notes) and can be looked up later — this is *storage*, not something the
  agent reasons over.
- **`app/main.py`** — FastAPI surface (`GET /`, `GET /metrics/...`,
  `POST /memo`, `GET /memos`, `GET /memos/{request_id}`).
- **`frontend/app.py`** — Streamlit demo UI. Contains **no credit logic** —
  it only calls the API and renders the response.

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
genuinely-diverging paths), and the API surface.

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
