# PHASE11_POLICY_IMPACT.md — Policy-change impact analysis

> **Agent: this is Phase 11, built after Phase 10. It adds a genuinely
> differentiated capability: when a lending policy changes, the agent
> re-evaluates the existing portfolio to find which loans are newly affected.
> All PROJECT_SPEC.md rules still hold.**

## Why this is valuable (and rare)

Risk teams constantly ask: "If we tighten this limit, what happens to our current
book?" Answering it manually means re-checking every loan against the new rule.
Almost no portfolio project does this — it's a real operational question and it's
inherently multi-step reasoning over many records. This is your strongest
differentiator.

## Two parts

### Part A — Portfolio store
Persist the scored applications (the HMDA portfolio you already ingest) with their
computed metrics and assigned tiers, so there is a "current book" to re-evaluate.
Table: `portfolio` (application_id, ltv, dti, risk_score, tier, current_status).

### Part B — Policy-diff engine
Given an OLD policy and a NEW policy (e.g. DTI limit 43% → 40%, or LTV threshold
95% → 90%), the agent:

```
load current portfolio → for each loan, re-run the DETERMINISTIC scoring under
the NEW policy → compare old tier vs new tier → identify NEWLY-FLAGGED loans →
summarize the impact → draft an impact report
```

Key points:
- **Re-scoring is deterministic** — the same Python scoring engine, just with new
  thresholds. The LLM does NOT decide who's affected; Python does.
- **The agent's job** is to reason about and *communicate* the impact: how many
  loans move tier, total exposure affected, which segments are hit hardest, what
  the report should say.
- The output is an **impact report** (drafted by the LLM from the deterministic
  results), not a decision. Humans decide whether to adopt the policy change.

## How the policy change is expressed

Let the user specify a change simply, e.g.:
- "Tighten DTI limit from 43% to 40%"
- "Lower max LTV from 95% to 90%"
- "Increase macro-stress offset"

The engine parses this into new thresholds and re-runs scoring. Keep it to the
parameters already in POLICY.md (LTV, DTI, rate bands, tiers) so it stays
deterministic and bounded.

## New MCP tools

- `load_portfolio()` — return the current scored book.
- `simulate_policy_change(changes)` — re-score the portfolio under new thresholds
  (deterministic), return the before/after per loan.

## The impact report includes

- Total loans in the portfolio.
- How many change tier under the new policy (e.g. "1,240 loans move from MEDIUM
  to HIGH").
- Total dollar exposure newly flagged.
- Which characteristics drive the change (e.g. "concentrated in loans with
  DTI 40–43%").
- A plain-language summary a risk officer could take to a committee.
- Explicit note: this is a simulation to inform a human decision, not an action.

## The proof test

1. **No-op change** — new policy == old policy → zero loans change tier.
2. **Tightening DTI 43%→40%** → a identifiable set of loans in the 40–43% DTI band
   move to a higher tier; report names the count and exposure.
3. **Tightening LTV 95%→90%** → loans in the 90–95% LTV band get newly flagged.

If re-scoring isn't deterministic (same input + same policy giving different
results), or if the LLM is deciding who's affected rather than Python, it's wrong
— fix until the re-scoring is pure and reproducible.

## Honest framing

"When a policy changes, the agent re-scores the existing portfolio deterministically
under the new thresholds and drafts an impact report — how many loans are newly
flagged, the exposure affected, and what's driving it — for a risk officer to act
on. The math is reproducible Python; the agent communicates the impact. It
simulates, it doesn't decide." This is a real risk-management use case and a
strong interview centerpiece.
