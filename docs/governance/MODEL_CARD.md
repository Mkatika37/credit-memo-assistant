# Model Card — AI Credit Memo Assistant

**Last updated:** Phase 14 Part 9 (production hardening + governance).
**Repository:** `credit-memo-assistant`.

## Framing

This document, `RISK_REGISTER.md`, and `FAIRNESS_TEST.md` are written to be
**aligned with the NIST AI Risk Management Framework (AI RMF 1.0)** — not
**"NIST-compliant."** The AI RMF is an organizational framework for how to
think about and manage AI risk (its four functions are Govern, Map,
Measure, Manage); it is not a code checklist a project can pass or fail.
What follows is how this project's real, already-implemented work maps
onto that framework, stated plainly and without overclaiming:

| RMF function | What that means here | Where it actually lives |
|---|---|---|
| **Govern** | Documented accountability, intended use, and non-negotiable rules | This card's Accountability section; `credit-memo-docs/PROJECT_SPEC.md` §7 (non-negotiables) |
| **Map** | Understanding this system's specific context, intended use, and risks | This card's Intended Use / Out-of-Scope sections; `RISK_REGISTER.md` |
| **Measure** | Actually testing and quantifying the risks identified | `eval/run.py` (quality/grounding/citation eval), `eval/fairness.py` (fairness), the security audit (see chat history / `credit-memo-docs/PHASE14_HARDENING.md`) |
| **Manage** | Prioritizing and acting on what Measure found | The guardrails layer, rate limiting, auth, container hardening, dependency hygiene (Phase 14 Parts 1–5) |

## Intended Use

Drafting **first-draft credit memos** for mortgage loan applications, for
review by a human loan officer or underwriter. Given a loan application,
the system:

- Computes LTV, DTI, and a rule-based, explainable risk score/tier in
  plain Python (`app/metrics.py`) — never by the LLM.
- Retrieves the specific lending-policy passages relevant to that
  application via hybrid (semantic + lexical) search over a 7-document
  policy corpus (`app/rag.py`).
- Has an LLM draft memo prose strictly from those computed facts and
  retrieved policy text, with every claim tied to a cited policy ID.
- Flags HIGH/CRITICAL-risk (or low-evidence-confidence) applications for
  mandatory human review.
- Lets a risk officer simulate a proposed policy-threshold change against
  the current loan portfolio before adopting it (`POST /policy-impact`).

The intended user is a **loan officer, underwriter, or risk/compliance
analyst** at a small-to-mid-size lender, using this as a drafting aid —
not a self-service or public-facing tool.

## Out-of-Scope Uses (explicit, not implied)

- **Making the lending decision.** The system never approves or denies a
  loan (LEND-005). `review_gate` only ever sets a boolean flag; a human
  always decides. This is enforced structurally (the graph has no
  "approve" action) and by the output guardrail (a missing human-review
  disclaimer is repaired, never omitted).
- **Predicting default probability.** Risk scoring is rule-based and
  explainable (fixed LTV/DTI/rate weight bands), not a model trained on
  historical default outcomes — this project has no outcome-labeled
  proprietary data to train one, and does not claim predictive accuracy.
- **Using protected characteristics in any way.** See `FAIRNESS_TEST.md`.
- **Consumer-facing or self-service use.** There is no authentication on
  most endpoints (only the two LLM-backed ones require an API key,
  Phase 14 Part 3), no rate limiting beyond a basic per-IP floor, and no
  user/session model. This is a decision-support tool for internal,
  trusted use, not a public product.
- **Large-scale / multi-tenant production use as-is.** SQLite persistence,
  a single-process FastAPI service, and no deployed infrastructure (Docker
  only, verified locally) mean this has not been validated at real
  production scale or multi-instance deployment.

## The Deterministic / Agentic Design

The project's central rule, enforced throughout: **deterministic math,
agentic language.**

- **Always deterministic, never the LLM:** `compute_ltv`, `compute_dti`,
  `compute_risk_score`, `assign_tier` (`app/metrics.py`) — pure functions,
  unit-tested, no LLM involvement, no I/O.
- **Deterministic retrieval, no LLM judgment:** policy retrieval
  (`app/rag.py`) — a fixed set of hybrid semantic+lexical queries; which
  policy text comes back is a function of the corpus and embedding/BM25
  math, not an LLM decision.
- **Agentic, bounded to reasoning and drafting:** a `triage` node routes
  each case down one of three paths based on deterministic rules (not the
  LLM); `investigate` (missing data or a borderline score) and
  `gather_evidence` (borderline/high LTV or DTI) let the LLM decide *how*
  to investigate — never *what the numbers are*; `draft_memo` writes prose
  from facts already computed. The investigation loop is hard-capped at 2
  iterations.
- **Guardrail-enforced, not just prompted:** the output guardrail
  independently re-derives every number the LLM could have legitimately
  used and rejects the memo if a number in the text doesn't trace back to
  that set — checked in code after the fact, not only asked for in the
  system prompt.

## Known Limitations (stated candidly)

- **LLM non-determinism vs. a hard grounding guarantee.** The same 20-case
  eval dataset has scored both 100% and 95% on the safety-critical
  grounding check across different runs, purely from how the model
  happened to phrase a sentence (e.g., writing an unlisted derived
  percentage-point delta). The output guardrail rejects such a memo
  outright rather than returning it — the safe behavior — but this remains
  an open, not fully resolved, tension.
- **Real LLM latency.** A single memo-drafting call takes roughly
  3–11 seconds observed p50/p95; a case that also needs the investigation
  loop or evidence gathering can involve 2–3 LLM calls and take
  significantly longer. Async request handling (Phase 14 Part 8) improves
  throughput under *concurrent* requests; it does not reduce this
  single-request latency.
- **Synthetic and single-state data.** The HMDA sample (3,000 rows) is
  Virginia-only, and the evidence documents (income verification,
  appraisals, etc.) are generated by a fixed-seed script, not real
  underwriting documents. Sufficient to prove the mechanism; not
  representative of any real lender's portfolio composition or
  discrepancy rates.
- **The risk model cannot learn.** By design (see Out-of-Scope), not an
  oversight — but it means the fixed weight bands cannot adapt to a real
  portfolio's actual observed default behavior.
- **Guardrails are pattern-based, not learned.** The prompt-injection and
  protected-characteristic detectors (`app/guardrails.py`) are
  regex/keyword lists. They reliably catch what they were built and
  tested against; a sufficiently rephrased attempt could plausibly evade
  them. A floor, not a comprehensive defense.
- **No real deployment.** Verified in Docker locally (build, run, a real
  end-to-end authenticated request); never deployed to any cloud
  environment. The optional AWS/CI-CD phase
  (`credit-memo-docs/AWS_DEPLOY.md`) has not been started.

## Accountability

- **Human-in-the-loop, always (LEND-005):** every application, regardless
  of tier, ends with a human loan officer's decision. The system produces
  a recommendation and a drafted memo, never an approval or denial.
- **Escalation is automatic and cannot be silently skipped:** HIGH/CRITICAL
  tier or evidence confidence below 0.7 forces `needs_review = True`
  (`app/nodes.py::review_gate_node`), and the missing-disclaimer repair in
  the output guardrail means a memo can't reach a reviewer without the
  human-review statement present.
- **Every memo is reconstructable (LEND-007):** inputs, computed metrics,
  cited policies (and, since Phase 14 Part 7, the exact chunk version/hash
  that grounded each citation), investigation notes, and evidence data are
  all persisted to the SQLite audit trail (`app/db.py`) and retrievable via
  `GET /memos/{request_id}`.
- **Repository/code ownership:** this is a single-maintainer project (see
  git history); there is no separate model-governance board, compliance
  team, or external review process — stated plainly rather than implying
  one exists.

## Data Sources

- **Loan applications:** a 3,000-row sample of real HMDA (Home Mortgage
  Disclosure Act) data for Virginia (`data/hmda_sample.csv`, sampled from
  `data/state_VA.csv`).
- **Lending policy corpus:** 7 hand-written policy documents
  (`data/policies/LEND-001.txt`–`LEND-007.txt`) covering LTV limits, DTI
  limits, interest-rate risk banding, tier/escalation rules, the
  human-in-the-loop requirement, fair-lending exclusions, and
  documentation/auditability requirements — not sourced from any real
  institution's actual policy manual.
- **Evidence documents** (income verification, appraisals, credit/bank
  summaries): synthetic, generated by a fixed-seed script
  (`scripts/generate_evidence_docs.py`) with deliberately-introduced
  discrepancies for a subset of applications, keyed to real HMDA
  `application_id`s. Not real underwriting documents.

## Evaluation Summary

Real numbers, produced by actually running the project's own suites
(re-run for this document; also see `credit-memo-docs/PROJECT_REPORT.pdf`
for a fuller writeup with methodology):

- **Test suite** (`pytest tests/`): 89/89 passing, real (non-mocked)
  LLM/embedding/DB calls throughout.
- **Quality eval** (`python -m eval.run`, 20 golden cases): metric
  correctness, policy-retrieval hit rate, citation validity, and
  review-flag/investigation-loop/discrepancy-handling correctness have
  each scored 100% on every observed run; the grounding check has ranged
  95–100% across different runs (see Known Limitations above).
- **Fairness test** (`python -m eval.fairness`): see `FAIRNESS_TEST.md` for
  the full real output — protected-attribute injection has zero effect on
  every deterministic output checked.
