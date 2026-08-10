# AI Credit Memo Assistant

**An agentic AI system that drafts mortgage credit memos — computed deterministically, written by an LLM, always reviewed by a human.**

An analyst submits a loan application; the system computes credit metrics, checks them against lending policy, assesses risk, and drafts a credit memo for a human underwriter to review. It turns roughly an hour of manual memo assembly into a policy-grounded draft in seconds — without ever letting the model touch a number.

`89/89 tests passing` · `100% eval score` (20-case golden set) · `NIST AI RMF-aligned governance` · deployable to AWS via Terraform (`infra/`)

## The problem

Assembling a credit memo by hand is slow and repetitive in a way that invites error under time pressure: pull the application, compute LTV/DTI correctly, check both against internal policy, find the specific policy sections that justify the call, write it up, and flag anything risky for senior review. Doing that for every application is where an underwriter's day disappears — and it's exactly the kind of precision-critical, repetitive task where a rushed human is more likely to miscite a policy or mis-transcribe a ratio than an independently-checked, deterministic calculation is.

This system doesn't remove the human from the decision — **a human always decides.** It removes the manual assembly: the ratios are computed once, correctly; the relevant policy is retrieved automatically instead of recalled from memory; the memo is drafted from those facts instead of typed from scratch; and every claim is tied to a citation an output guardrail has already verified exists.

## Key features

- **Deterministic credit analysis** — LTV, DTI, and a rule-based, explainable risk score/tier computed in plain, unit-tested Python. The LLM never computes or alters a number.
- **Real agentic behavior, not just an LLM wrapper** — a triage node routes each case: clean applications draft immediately; borderline or incomplete ones enter a bounded LLM-reasoning loop (capped at 2 passes, never spins); borderline/high-risk cases trigger LLM-directed evidence gathering against supporting documents.
- **Policy-grounded, cited drafting** — hybrid semantic + lexical retrieval (ChromaDB + BM25, fused by Reciprocal Rank Fusion) over a real lending-policy corpus; every citation is traceable to the exact policy chunk that grounded it.
- **Guardrails that actually reject bad output** — input guardrails block malformed data, protected-characteristic fields, and prompt injection before the agent ever runs; output guardrails independently re-derive every number a memo is allowed to contain and reject hallucinated citations or ungrounded figures outright.
- **Multi-document evidence gathering** — for borderline LTV/DTI cases, the LLM decides which supporting documents to pull; the stated-vs-verified comparison and any recomputed ratio are pure Python.
- **Policy-impact simulation** — re-score an entire loan portfolio against a proposed policy-threshold change before adopting it, deterministically, from either a UI slider or a plain-English instruction.
- **Production hardening** — rate limiting, API-key auth, non-root containers, pinned + CVE-checked dependencies, per-request observability (latency/tokens/cost).
- **NIST AI RMF-aligned governance** — a model card, a risk register, and a fairness test that proves (with real code execution, not assertion) that protected characteristics have no path to influence a score, tier, or memo. See [`docs/governance/`](docs/governance/).
- **Infrastructure as code** — the full stack (VPC, ECS Fargate, RDS, ALB, Secrets Manager) deploys to AWS via Terraform. See [`infra/`](infra/).

## Architecture

**The core design rule: deterministic math, agentic language.** Every financial calculation runs in plain Python; the LLM's only jobs are drafting memo prose from facts already computed and reasoning about *how* to investigate a case — never deciding what the numbers are. This isn't just a convention: the output guardrail independently re-derives every number a memo could legitimately contain and rejects the memo if one doesn't trace back to that set.

### End-to-End Workflow

```mermaid
flowchart TB

    %% =====================================================
    %% USER & APPLICATION ENTRY
    %% =====================================================

    USER["👤 Underwriter / Analyst"]
    UI["Streamlit UI"]
    API["FastAPI Service"]
    AUTH["API Key Authentication<br/>Rate Limiting"]
    INPUT["Input Guardrails"]

    USER --> UI
    UI --> API
    API --> AUTH
    AUTH --> INPUT

    %% =====================================================
    %% LANGGRAPH AGENT
    %% =====================================================

    INPUT --> INGEST["1 · Ingest<br/>Load Loan Application"]

    INGEST --> METRICS["2 · Compute Metrics<br/>Python · LTV · DTI"]

    METRICS --> POLICY["3 · Retrieve Policy<br/>Hybrid RAG"]

    POLICY --> RISK["4 · Assess Risk<br/>Risk Score · Risk Tier"]

    RISK --> TRIAGE{"5 · Triage"}

    %% =====================================================
    %% CLEAN PATH
    %% =====================================================

    TRIAGE -->|"Clean & Complete"| DRAFT["8 · Draft Memo<br/>LLM Generates Grounded Prose"]

    %% =====================================================
    %% INVESTIGATION PATH
    %% =====================================================

    TRIAGE -->|"Missing Fields or<br/>Borderline Score"| INVESTIGATE["6 · Investigate<br/>LLM Reasoning"]

    INVESTIGATE -->|"Re-evaluate<br/>Maximum 2 Loops"| METRICS

    %% =====================================================
    %% EVIDENCE PATH
    %% =====================================================

    TRIAGE -->|"Borderline / High<br/>LTV or DTI"| EVIDENCE["7 · Gather Evidence<br/>LLM Selects Relevant Documents"]

    EVIDENCE --> VERIFY["Python Evidence Verification<br/>Compare Stated vs Verified Values<br/>Recompute LTV / DTI if Required"]

    VERIFY --> DRAFT

    %% =====================================================
    %% OUTPUT & HUMAN REVIEW
    %% =====================================================

    DRAFT --> REVIEW["9 · Review Gate<br/>Risk + Evidence Confidence"]

    REVIEW --> OUTPUT["Output Guardrails<br/>Citation Validation<br/>Number Grounding"]

    OUTPUT --> PERSIST["Persist Results<br/>Memo · Audit Trail · Metrics"]

    PERSIST --> RESPONSE["FastAPI Response<br/>Memo · Risk · Evidence · Observability"]

    RESPONSE --> HUMAN["👤 Human Underwriter<br/>Final Lending Decision"]

    %% =====================================================
    %% RAG SUPPORTING SERVICES
    %% =====================================================

    POLICY -.-> SEMANTIC["ChromaDB<br/>Semantic Search"]

    POLICY -.-> LEXICAL["BM25<br/>Lexical Search"]

    SEMANTIC -.-> FUSION["Reciprocal Rank Fusion<br/>RRF"]

    LEXICAL -.-> FUSION

    FUSION -.-> POLICY

    %% =====================================================
    %% LLM PROVIDERS
    %% =====================================================

    INVESTIGATE -.-> LLM["Anthropic Claude<br/>or OpenAI"]

    EVIDENCE -.-> LLM

    DRAFT -.-> LLM

    %% =====================================================
    %% EVIDENCE SOURCES
    %% =====================================================

    EVIDENCE -.-> DOCS["Supporting Documents<br/>Income Verification<br/>Appraisal<br/>Bank Summary<br/>Credit Summary"]

    %% =====================================================
    %% DATABASE
    %% =====================================================

    PERSIST -.-> DB["Persistence Layer<br/>SQLite · Local<br/>PostgreSQL · AWS RDS"]

    %% =====================================================
    %% OBSERVABILITY
    %% =====================================================

    METRICS -.-> OBS["Observability<br/>Node Latency · Tokens · Cost"]
    POLICY -.-> OBS
    RISK -.-> OBS
    INVESTIGATE -.-> OBS
    EVIDENCE -.-> OBS
    DRAFT -.-> OBS

    %% =====================================================
    %% STYLES
    %% =====================================================

    classDef user fill:#E8F5E9,stroke:#2E7D32,stroke-width:2px,color:#1B1B1B;
    classDef interface fill:#E3F2FD,stroke:#1565C0,stroke-width:2px,color:#1B1B1B;
    classDef security fill:#FDECEC,stroke:#C62828,stroke-width:2px,color:#1B1B1B;
    classDef deterministic fill:#EAF2FF,stroke:#2962A3,stroke-width:2px,color:#1B1B1B;
    classDef agent fill:#F1EBFF,stroke:#6546B5,stroke-width:2px,color:#1B1B1B;
    classDef decision fill:#FFF3E0,stroke:#EF6C00,stroke-width:2px,color:#1B1B1B;
    classDef support fill:#F5F5F5,stroke:#616161,stroke-width:1.5px,color:#1B1B1B;
    classDef output fill:#E0F2F1,stroke:#00897B,stroke-width:2px,color:#1B1B1B;

    class USER,HUMAN user;

    class UI,API,RESPONSE interface;

    class AUTH,INPUT,OUTPUT security;

    class INGEST,METRICS,POLICY,RISK,VERIFY,REVIEW deterministic;

    class INVESTIGATE,EVIDENCE,DRAFT agent;

    class TRIAGE decision;

    class SEMANTIC,LEXICAL,FUSION,LLM,DOCS,DB,OBS support;

    class PERSIST output;
```

A **triage** node inspects each case and decides the path — this is what makes it a genuine agent, not just a linear LLM workflow:

- **Clean, complete, non-borderline** → straight to `draft_memo`.
- **Missing a required field, or a risk score within ±0.05 of a tier boundary** → routed to `investigate`, where the LLM reasons about the gap and the case is re-triaged with that context.
- **Borderline/high LTV or DTI** → routed to `gather_evidence`, where the LLM decides which supporting documents this case needs.

Three applications — clean, borderline, and missing-a-field — take genuinely different paths through the graph and log a different `loop_count`. See [`tests/test_agent.py`](tests/test_agent.py).

| Module | Responsibility |
|---|---|
| [`app/metrics.py`](app/metrics.py) | Deterministic LTV/DTI/risk-score/tier. Pure functions, unit-tested, no I/O. |
| [`app/rag.py`](app/rag.py) | Hybrid (semantic + lexical) retrieval over `data/policies/`, with chunk-hash provenance. |
| [`app/tools.py`](app/tools.py) | The same operations exposed as governed MCP tools via FastMCP. |
| [`app/llm.py`](app/llm.py) | Provider-configurable LLM client (Anthropic or OpenAI). The only module that calls an LLM. |
| [`app/nodes.py`](app/nodes.py) / [`app/agent.py`](app/agent.py) | The LangGraph nodes and the graph itself, including the triage/investigate loop. |
| [`app/db.py`](app/db.py) | Audit trail, scored portfolio, and observability metrics — SQLite locally, RDS Postgres in AWS. |
| [`app/guardrails.py`](app/guardrails.py) | Input/output guardrails — grounding, citation validity, protected-content screening. |
| [`app/observability.py`](app/observability.py) | Per-node timing, LLM token/cost tracking. |
| [`app/main.py`](app/main.py) | FastAPI surface — `POST /memo`, `POST /policy-impact`, `GET /portfolio`, `GET /metrics`, and more. |
| [`eval/`](eval/) | The evaluation suite and the fairness test. |
| [`frontend/`](frontend/) | Multipage Streamlit demo UI. **No credit logic** — it only calls the API and renders the response. |

## Tech stack

| Layer | Technology | Why |
|---|---|---|
| Language | Python 3.11 | One language across the whole stack |
| Agent orchestration | [LangGraph](https://github.com/langchain-ai/langgraph) | The triage/review-gate branches are genuine conditional edges, not a linear script |
| LLM plumbing | [LangChain](https://github.com/langchain-ai/langchain) | One provider-agnostic interface for Anthropic Claude or OpenAI |
| API | FastAPI + Uvicorn | Async-native, matching the agent graph's async execution end-to-end |
| Validation | Pydantic | The typed contract enforced at every stage boundary |
| Retrieval | ChromaDB + sentence-transformers (`all-MiniLM-L6-v2`) + `rank-bm25` | Hybrid semantic + lexical search — dense embeddings alone under-retrieve exact financial keywords |
| Tools | MCP via [FastMCP](https://github.com/jlowin/fastmcp) | A governed, independently-invocable tool surface |
| Data | Pandas, real HMDA CSV | Real public mortgage-disclosure data, not synthetic applications |
| Storage | SQLite (local) / PostgreSQL (AWS, via `DATABASE_URL`) | One codebase, one backend switch — no environment-specific code paths |
| Auth / rate limiting | `slowapi`, `secrets.compare_digest` | Simple, in-process, no extra infrastructure required at this scale |
| UI | Streamlit | A real, usable demo surface with no separate JS build |
| Tests | Pytest (89 tests) | Real, non-mocked LLM/embedding/DB calls throughout |
| Container | Docker, non-root user | Standard container-hardening baseline |
| Cloud (optional) | AWS ECS Fargate, RDS, ECR, Secrets Manager, ALB — via Terraform | Infrastructure as code, reproducible, torn down when not demoing |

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

Covers deterministic metrics (all tier boundaries + missing-value cases), RAG retrieval, the agentic triage/investigate/loop behavior (three genuinely-diverging paths), the full API surface, and the guardrails layer. Run `python -m eval.run` separately for the scored agent-quality report — an evaluation harness against known-correct outcomes, not a pass/fail unit test. Run `python -m eval.fairness` for the fairness test.

### Docker

```bash
docker build -t credit-memo-assistant .
docker run --rm -p 8000:8000 --env-file .env credit-memo-assistant
```

The container serves the FastAPI backend only; run the Streamlit UI locally against it (set `API_URL=http://localhost:8000`) if you want the demo surface too. The SQLite audit trail (`data/credit_memo.db`) lives inside the container's filesystem, so it resets on `docker rm`; mount a volume (`-v $(pwd)/data:/app/data`) if you want it to survive restarts.

### AWS 

The full stack — VPC, ECS Fargate, RDS Postgres, ALB, Secrets Manager — deploys via Terraform in [`infra/`](infra/):

```bash
cd infra/bootstrap && terraform init && terraform apply   # one-time: S3 state backend
cd .. && cp backend.hcl.example backend.hcl                # fill in your AWS account ID
terraform init -backend-config=backend.hcl && terraform apply
```

Designed to be stood up for a demo and torn down (`terraform destroy`) to avoid ongoing cost.

## The scope

**What it does:**
- Ingests a mortgage loan application.
- Computes LTV, DTI, and a rule-based, explainable risk score/tier.
- Retrieves relevant lending policy via hybrid RAG (semantic + lexical search over `data/policies/`).
- Drafts a credit memo grounded in the computed facts and retrieved policy, with every claim tied to a cited, verified policy ID.
- Routes HIGH/CRITICAL applications — and anything it can't resolve — to human review.

**What it does NOT do (and never claims to):**
- Make the final lending decision. **A human always decides.** The agent graph has no "approve" action anywhere in it.
- Predict default probability with a trained ML model. That requires proprietary outcome-labeled data this project doesn't have; risk scoring here is **rule-based and explainable**, not predictive.
- Use protected demographic attributes to influence a credit decision — enforced at three independent layers and proven by a dedicated fairness test (`docs/governance/FAIRNESS_TEST.md`).
- Use real underwriting documents for its evidence-gathering demo — the supporting documents are synthetic, fixed-seed generated, with deliberate discrepancies for a subset of cases.

Every HIGH or CRITICAL risk tier is flagged (`needs_review: true`) and the UI shows a visible "flagged for human underwriter review" banner. The memo is always a *draft for review*, never a decision.
