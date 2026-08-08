# BUILD_PLAN.md — Sequenced phases

> **Agent: build in this order. Do not start a phase until the previous phase's
> "Done when" check passes. After each phase, run the tests and report results.**

Each phase is small on purpose. Small phases = the agent stays correct and you
can verify each step.

---

## Phase 0 — Scaffold
Create the repo structure from PROJECT_SPEC.md §8, `requirements.txt`,
`.env.example`, and a stub FastAPI app that returns `{"status":"ok"}` on `GET /`.

**Done when:** `uvicorn app.main:app` starts and `GET /` returns ok.

---

## Phase 1 — Deterministic metrics (the safe core, build first)
Implement `metrics.py`: `compute_ltv`, `compute_dti`, `compute_risk_score`,
`assign_tier`. Pure functions, no LLM, no I/O. Write `tests/test_metrics.py`
covering each tier boundary and edge cases (zero income, missing values).

**Done when:** `pytest tests/test_metrics.py` passes with all tiers covered.

---

## Phase 2 — Data models + HMDA ingestion
Define Pydantic models in `models.py` (LoanApplication, CreditMetrics,
MemoResult). Implement ingestion that loads the real HMDA sample CSV
(see HMDA_DATA.md) and maps rows to LoanApplication, validating each.

**Done when:** a script loads the HMDA sample and prints N valid applications,
rejecting malformed rows instead of crashing.

---

## Phase 3 — Policy RAG (ChromaDB)
Implement `rag.py`: embed the lending policies in `data/policies/` into ChromaDB
using `all-MiniLM-L6-v2`, and a `retrieve(query, k)` returning policy id + text.
Write `tests/test_rag.py` asserting a known query returns the expected policy.

**Done when:** `pytest tests/test_rag.py` passes; a VaR/limit-style query returns
the right policy by semantic search.

---

## Phase 4 — MCP tools (FastMCP)
Implement `tools.py`: expose `get_application`, `compute_metrics`,
`retrieve_policy` as MCP tools via FastMCP. Tools wrap the deterministic
functions — they don't reimplement logic.

**Done when:** the MCP tools list correctly and each returns valid output when
called directly.

---

## Phase 5 — LLM client
Implement `llm.py`: a provider-configurable client (env var picks Anthropic or
OpenAI; API key from env). One function: `draft_memo(facts) -> str`. System
prompt enforces: use ONLY provided facts, cite policy IDs, never invent numbers,
under ~180 words.

**Done when:** given a facts dict, it returns a memo string using a real API call.

---

## Phase 6 — LangGraph workflow (assemble the agent)
Implement `nodes.py` (the 6 nodes) and `agent.py` (the graph with the conditional
review_gate edge from PROJECT_SPEC.md §5). Wire nodes to the components from
Phases 1–5. Typed state object carries the application through the graph.

**Done when:** invoking the graph on one HMDA application returns a drafted memo;
a high-risk application routes through the review flag.

---

## Phase 6.5 — Agentic investigation behavior (makes it truly agentic)
**Only after Phase 6's linear graph works.** Following AGENTIC_BEHAVIOR.md, add:
(1) a triage node that routes clean vs. borderline/incomplete cases differently,
(2) an investigate node that dynamically picks which tools to call based on what's
missing, and (3) a bounded re-assessment loop (max 2 iterations). Deterministic
core stays untouched — this wraps around it.

**Done when:** three test applications (clean / borderline / missing-field) take
**genuinely different paths** through the graph, and the loop never exceeds 2
iterations. This is the test that proves the agency is real, not theater.

---

## Phase 7 — FastAPI surface
Implement `main.py`: `POST /score` (one application → memo), `POST /score-batch`
(up to 100), `GET /health`. Wire to the agent. Add `tests/test_api.py`.

**Done when:** `pytest tests/test_api.py` passes; `POST /score` returns a memo
with cited policies and a risk tier.

---

## Phase 7.5 — Streamlit UI (the demo surface)
Following FRONTEND.md, build a single-page Streamlit app in `frontend/app.py`
that calls the FastAPI `/score` endpoint and renders the result: input form,
preset example buttons (clean/borderline/high-risk), colored risk-tier badge,
LTV/DTI metric cards, the drafted memo, cited policies, and a human-review banner.
The UI contains NO credit logic — it only calls the API.

**Done when:** `streamlit run frontend/app.py` shows the form; entering a loan (or
clicking a preset) displays a formatted memo with tier badge and cited policies;
the high-risk preset shows the review banner.

---

## Phase 8 — Docker + README
Write the `Dockerfile`, confirm the app runs in a container, and write a README
(what it is, the deterministic/agentic split, how to run, the human-in-the-loop
boundary).

**Done when:** `docker build` + `docker run` serves the API; README is complete.

---

## Phase 9 (OPTIONAL) — AWS deploy + CI/CD
Only after Phases 0–8 are green. Containerize to ECR, deploy on ECS Fargate with
RDS PostgreSQL (swap SQLite), secrets in Secrets Manager, and a GitHub Actions
pipeline (test → build → push → deploy). See AWS_DEPLOY.md.

**Done when:** a `git push` deploys a working service to Fargate.
