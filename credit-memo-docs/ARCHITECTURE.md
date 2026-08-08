# ARCHITECTURE.md — How the pieces fit

> **Agent: reference this for how components connect. PROJECT_SPEC.md is the
> rules; this is the map.**

## Flow of one credit assessment

```
   Loan application (from HMDA row or API request)
        │
        ▼
   ┌─────────────────────────── LangGraph agent ───────────────────────────┐
   │                                                                        │
   │  ingest ─► compute_metrics ─► retrieve_policy ─► assess_risk ─► draft  │
   │  (Pydantic) (LTV/DTI,Python) (RAG, ChromaDB)   (rules,Python)  (LLM)   │
   │                                                    │                   │
   │                                          risk tier │                   │
   │                                                    ▼                   │
   │                                            review_gate                 │
   │                                    HIGH/CRITICAL ─► flag for human      │
   │                                    LOW/MEDIUM   ─► present draft        │
   └────────────────────────────────────────────────────────────────────────┘
        │
        ▼
   Credit memo  (metrics + cited policies + tier + review flag)
```

## The deterministic / agentic boundary (the core idea)

```
   DETERMINISTIC (Python — the truth)        AGENTIC (LLM — the words)
   ─────────────────────────────────        ─────────────────────────
   • LTV, DTI computation                    • drafts the memo prose
   • risk score + tier                       • explains the reasoning
   • policy threshold checks                 • summarizes for the reader
   • review-gate routing                     • NEVER computes a number
```

The LLM receives a **facts object** (already-computed metrics + retrieved policy
text) and only turns it into readable prose. It cannot change a number because
it never computes one.

## Component responsibilities

- **models.py** — Pydantic schemas; the contract between every stage.
- **metrics.py** — pure deterministic finance math; the most-tested file.
- **rag.py** — ChromaDB semantic retrieval over `data/policies/`.
- **tools.py** — FastMCP wrappers exposing the above as governed tools.
- **llm.py** — provider-configurable LLM client; the only thing that calls out.
- **nodes.py / agent.py** — LangGraph nodes and the graph wiring them together.
- **main.py** — FastAPI surface: `/score`, `/score-batch`, `/health`.

## Why LangGraph (not a plain script)

The `review_gate` is a **conditional edge** — the path depends on the computed
risk tier. That branching (present vs. escalate) is what makes this an agent
graph and not a linear function, and it's the natural place for the
human-in-the-loop requirement (LEND-005).

## State object (carried through the graph)

```
CreditState:
  application     # the validated LoanApplication
  metrics         # LTV, DTI (deterministic output)
  policy          # retrieved policy chunks + IDs
  risk_score      # 0–1
  risk_tier       # LOW/MEDIUM/HIGH/CRITICAL
  needs_review    # bool (set by review_gate)
  memo            # final drafted text
  audit           # metrics + policy IDs + tier + review flag (LEND-007)
```
