# AGENTIC_BEHAVIOR.md — Making the agent genuinely agentic

> **Agent: this extends PROJECT_SPEC.md. Apply it only in Phase 6.5, AFTER the
> basic linear graph (Phase 6) works and its tests pass. The rules in
> PROJECT_SPEC.md still hold — especially "deterministic math, agentic language."**

## Why this exists

The basic graph (Phase 6) runs the same steps every time — that's an LLM
*workflow*, not truly agentic. This phase makes the agent **decide how to handle
each case**: clean cases flow straight through; borderline or incomplete cases
trigger an investigation whose path depends on what the agent finds. That
case-dependent path is what makes it genuinely agentic.

## The one hard boundary (unchanged)

The agentic behavior wraps AROUND the deterministic core, never inside it.
- The LLM/agent may decide **what to investigate, which tool to call, whether to
  loop.**
- The LLM/agent must NEVER compute LTV/DTI, set the risk score, or decide the
  tier. Those stay pure Python.

You are making the *decision layer* smarter — not letting the model do math.

## The three behaviors (build in this order)

### 1. Investigation branching (foundation)
Add a **triage** node after `assess_risk` that inspects the case and decides the
path:

- **Missing required fact** (e.g. no property_value → can't trust LTV) → route to
  investigate.
- **Borderline score** (within a small margin of a tier boundary, e.g. score
  within ±0.05 of 0.30 / 0.60 / 0.80) → route to investigate.
- **Clean & confident** → route straight to `draft_memo`.

The triage decision is deterministic (Python inspecting the state) — the *agentic*
part is that the graph path now genuinely differs per case.

### 2. Dynamic tool selection (inside investigate)
The `investigate` node does NOT run a fixed script. Based on what triage flagged,
it chooses which tool(s) to call:

- missing property_value → call the tool that supplies/estimates it (or flag it).
- borderline on DTI → re-call `retrieve_policy` with a DTI-specific query for more
  context.
- missing/odd interest_rate → call the relevant tool.

The agent calls **only what the specific case needs**, not everything.

### 3. Bounded re-assessment loop (the cycle)
After investigate gathers more, loop back to `compute_metrics` / `assess_risk`
with the new information, then re-triage.

- **Hard cap: max 2 investigation loops.** Track a loop counter in state.
- On exceeding the cap, stop looping and route to `draft_memo` with a clear note
  that the case is unresolved, OR escalate to human review — never spin.

## Updated graph

```
ingest → compute_metrics → retrieve_policy → assess_risk → TRIAGE
                                                             │
                            ┌────────────────────────────────┼─────────────────┐
                            ▼ clean/confident                ▼ needs investigation
                        draft_memo                       INVESTIGATE
                            │                    (choose tools by what's missing)
                            ▼                                 │
                        review_gate                           ▼
                            │              loop < 2?  ── yes ──► back to compute_metrics
                            ▼                    │
                          output               no ──► draft_memo (note: unresolved)
```

## Updated state (add these fields)

```
CreditState (additions):
  needs_investigation   # bool, set by triage
  missing_fields        # list[str] triage found
  investigation_notes   # what the agent gathered
  loop_count            # int, bounded (max 2)
```

## The test that proves it's real (not theater)

Provide THREE applications and assert the paths differ:
1. **Clean, complete, mid-tier** → goes straight to draft, `loop_count == 0`.
2. **Borderline score** (near a tier boundary) → triggers investigate at least once.
3. **Missing a required field** → triggers investigate, records the missing field,
   and either resolves or escalates within the loop cap.

If all three take the same path, the behavior is fake — fix it until the paths
genuinely diverge based on the case.

## Interview one-liner this earns you

"The agent inspects each application and decides how to handle it — clean cases
draft immediately; borderline or incomplete ones trigger an investigation where
the agent chooses which tools to call and loops back to re-assess, up to a
bounded number of iterations, before drafting or escalating. The path depends on
what the agent discovers." — every word defensible.
