# PHASE14_HARDENING.md — Security fixes + enhancements

> **Agent: this is Phase 14, done after Phase 13, before deployment. It fixes the
> gaps found in the security audit AND adds four enhancements. All PROJECT_SPEC.md
> rules still hold — deterministic math, human decides, no demographic factors.
> Keep numbers/claims honest. Commit after each part.**

Order: security fixes first (Parts 1–5, they're deployment blockers), then
enhancements (Parts 6–9).

---

## PART 1 — Fix guardrail inconsistency
The audit found POST /policy-impact never calls validate_input, unlike /memo.
Apply the same input guardrails (and where sensible, output validation) to the
policy-impact endpoint so guardrail coverage is uniform across BOTH LLM-drafting
endpoints. Add a test proving /policy-impact now rejects malformed/injection input.

## PART 2 — Rate limiting
Add rate limiting (e.g. slowapi) to the API, especially the LLM-backed endpoints,
to prevent unlimited/costly calls. Sensible per-IP limits. Add a test that
exceeding the limit returns 429.

## PART 3 — API-key authentication
Add simple API-key auth: requests must present a valid key (from an env var) in a
header. Protect the LLM-backed endpoints. Keep it simple and documented. Add a
test that missing/invalid key is rejected (401/403) and a valid key passes.

## PART 4 — Container + exception hardening
- Add a non-root USER to the Dockerfile.
- Stop leaking exception details: replace `detail=str(exc)` with a generic error
  message + a logged internal error (don't return stack traces / internal messages
  to the client).

## PART 5 — Dependency hygiene
- Pin dependencies to exact versions (== not >=) and/or add a lockfile.
- Upgrade chromadb past 1.5.8 (addresses CVE-2026-45829, CVSS 10.0 — even though
  the embedded client isn't exposed, this is cheap defense-in-depth).
- Re-run the full test suite to confirm nothing broke with the upgrades.

---

## PART 6 — Hybrid RAG (BM25 + semantic)
Upgrade the policy retrieval to hybrid retrieval: combine the existing ChromaDB
semantic search with BM25 lexical retrieval, then merge/rerank results. Rationale:
financial policy queries are often keyword-exact ("debt-to-income", "single-name
concentration limit") where dense embeddings alone under-retrieve. Keep the
retrieval interface unchanged so the rest of the app doesn't change. Add a test
showing a keyword-exact query retrieves the right policy via the lexical path.

## PART 7 — Chunk hashing before embedding
Add a content hash (e.g. SHA-256) to each policy chunk before embedding. Use it
for: idempotent ingestion (skip re-embedding unchanged chunks), change detection,
and provenance (record which chunk version grounded a memo). Store the hash with
each chunk. Add a test showing re-ingesting unchanged content doesn't re-embed.

## PART 8 — FastAPI async
Convert the request-handling path to async where it helps (the LLM/IO-bound calls),
so the API doesn't block on LLM I/O and can handle concurrent requests. Be honest
in comments/README: this improves throughput under concurrency, not single-request
latency. Confirm tests still pass.

## PART 9 — NIST AI RMF governance pack (documentation)
Create governance documents under docs/governance/:
- **MODEL_CARD.md** — intended use, out-of-scope uses, the deterministic/agentic
  design, known limitations, who's accountable, data sources, evaluation summary.
- **RISK_REGISTER.md** — a table of identified risks (hallucination, fair-lending,
  data drift, injection, availability) each with likelihood, impact, and the
  mitigation already in place or planned.
- **FAIRNESS_TEST.md** + a fairness test in the eval suite — demonstrate that
  outcomes do NOT correlate with protected attributes. Since the system excludes
  demographic fields, the test confirms that injecting a protected attribute has
  ZERO effect on the risk tier/score (run the same application with/without a
  protected field, assert identical output). This proves the exclusion works.

Frame it honestly as "aligned with NIST AI RMF (Govern/Map/Measure/Manage)", not
"NIST-compliant" — RMF is an organizational framework, not a code checklist.

---

## Definition of done
- Both LLM endpoints have uniform guardrails; rate limiting + auth enforced.
- Container runs non-root; no exception leakage; deps pinned; chromadb upgraded.
- Hybrid retrieval working; chunk hashing in place; async request path.
- Governance docs written; fairness test proves protected-attribute invariance.
- Full test suite + eval pass. README updated with a "Security & Governance"
  section. Everything committed.

## Honest note
This makes the project genuinely production-shaped and governance-aware. In
interviews: "I ran a CVE-checked security audit of my own project, then fixed the
gaps — auth, rate limiting, guardrail consistency, container hardening — and added
NIST-aligned governance docs and a fairness test." Found-it-yourself-then-fixed-it
is a strong, senior signal. Keep every claim tied to what's actually implemented.
