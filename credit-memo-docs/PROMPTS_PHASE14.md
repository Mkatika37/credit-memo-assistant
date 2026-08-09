# PROMPTS_PHASE14.md — Prompts for security hardening + enhancements

Do these AFTER Phase 13, BEFORE deployment. One prompt at a time, verify each,
commit after each. Put PHASE14_HARDENING.md in the project root first.

Order: security fixes (14.1–14.5) first — they're deployment blockers — then the
four enhancements (14.6–14.9).

---

## PROMPT 14.1 — Fix guardrail inconsistency

```
Start Phase 14 Part 1 from @credit-memo-docs/PHASE14_HARDENING.md. The security
audit found POST /policy-impact never calls validate_input, unlike /memo. Apply
the same input guardrails (and output validation where sensible) to the
/policy-impact endpoint so both LLM-drafting endpoints have uniform guardrail
coverage. Add a test proving /policy-impact now rejects malformed and injection
input. Run the tests and show results.
```
**Check:** /policy-impact now rejects bad input; test passes.

## PROMPT 14.2 — Rate limiting

```
Phase 14 Part 2. Add rate limiting (slowapi or similar) to the API, with sensible
per-IP limits, especially on the LLM-backed endpoints to prevent unlimited costly
calls. Add a test that exceeding the limit returns HTTP 429. Run tests and show
results.
```
**Check:** rate limit enforced; exceeding it returns 429.

## PROMPT 14.3 — API-key authentication

```
Phase 14 Part 3. Add simple API-key authentication: requests must present a valid
key (read from an env var) in a header; protect the LLM-backed endpoints. Keep it
simple and documented in the README and .env.example. Add tests: missing/invalid
key rejected (401/403), valid key passes. Run tests and show results.
```
**Check:** endpoints require a valid API key; tests pass.

## PROMPT 14.4 — Container + exception hardening

```
Phase 14 Part 4. Two fixes from the audit: (1) add a non-root USER to the
Dockerfile (standard container hardening); (2) stop leaking exception details —
replace detail=str(exc) with a generic client-facing error message while logging
the real error internally. Confirm the container still builds and the app still
runs, and add/adjust a test for the sanitized error response.
```
**Check:** Dockerfile runs non-root; errors no longer leak internals.

## PROMPT 14.5 — Dependency hygiene + chromadb upgrade

```
Phase 14 Part 5. (1) Pin all dependencies to exact versions (== not >=) and/or add
a lockfile for reproducible installs. (2) Upgrade chromadb past 1.5.8 to address
CVE-2026-45829 (CVSS 10.0) as defense-in-depth, keeping the embedded PersistentClient
usage. Then re-run the FULL test suite and the eval to confirm nothing broke with
the pin/upgrade. Show me the results.
```
**Check:** deps pinned; chromadb > 1.5.8; full suite + eval still pass.

**Commit checkpoint:** after 14.5, the security gaps are closed. Good place to
merge to master before enhancements.

---

## PROMPT 14.6 — Hybrid RAG (BM25 + semantic)

```
Phase 14 Part 6 from @credit-memo-docs/PHASE14_HARDENING.md. Upgrade policy
retrieval to HYBRID retrieval: combine the existing ChromaDB semantic search with
BM25 lexical retrieval, then merge/rerank the results. Rationale: financial policy
queries are often keyword-exact where dense embeddings under-retrieve. Keep the
retrieve() interface unchanged so nothing else in the app changes. Add a test
showing a keyword-exact query (e.g. "debt-to-income") retrieves the right policy
via the lexical path. Run tests and show results.
```
**Check:** hybrid retrieval works; keyword-exact query retrieves correctly.

## PROMPT 14.7 — Chunk hashing

```
Phase 14 Part 7. Add a SHA-256 content hash to each policy chunk before embedding.
Use it for idempotent ingestion (skip re-embedding unchanged chunks), change
detection, and provenance (record which chunk version grounded a memo). Store the
hash with each chunk. Add a test showing that re-ingesting unchanged content does
not re-embed. Run tests and show results.
```
**Check:** chunks carry hashes; unchanged re-ingest skips re-embedding.

## PROMPT 14.8 — FastAPI async

```
Phase 14 Part 8. Convert the request-handling path to async where it helps (the
LLM / IO-bound calls) so the API doesn't block on LLM I/O and can serve concurrent
requests. Add a comment/README note being honest that this improves throughput
under concurrency, not single-request latency. Confirm the full test suite still
passes. Show me results.
```
**Check:** async path in place; tests still pass.

## PROMPT 14.9 — NIST governance pack + fairness test

```
Phase 14 Part 9 from @credit-memo-docs/PHASE14_HARDENING.md. Create governance docs
under docs/governance/: MODEL_CARD.md (intended use, out-of-scope, the
deterministic/agentic design, limitations, accountability, data sources, eval
summary), RISK_REGISTER.md (table of risks — hallucination, fair-lending, drift,
injection, availability — each with likelihood, impact, mitigation), and a
FAIRNESS_TEST.md plus an actual fairness test in the eval suite. The fairness test
must prove protected-attribute invariance: run the same application with and without
an injected protected attribute (e.g. race/gender) and assert the risk tier/score
is IDENTICAL — demonstrating the demographic exclusion works. Frame everything as
"aligned with NIST AI RMF (Govern/Map/Measure/Manage)", not "compliant". Run the
fairness test and show results.
```
**Check:** governance docs written; fairness test proves identical output with/without
a protected attribute.

## PROMPT 14.10 — Final integration

```
Run the full test suite and the eval one final time. Update the README with a
"Security & Governance" section documenting: the auth + rate limiting, uniform
guardrails, container/exception hardening, pinned deps + chromadb upgrade, hybrid
retrieval, chunk hashing, async, and the NIST-aligned governance docs + fairness
test. Commit everything and merge Phase 14 to master. Give me a final summary of
what changed and the total test count.
```
**Check:** everything passes; README updated; merged.

---

## After Phase 14
Now deploy (Phase 9) — you'll be deploying a genuinely hardened, governance-aware
version. Deploy → verify → capture proof → destroy.

## Tips
- One prompt at a time; verify each Check; commit after each.
- Keep all claims honest — tie every statement to what's actually implemented.
- If a mechanical step feels slow, a faster model is fine for it; keep the capable
  model for the RAG (14.6) and governance (14.9) work where quality matters.
