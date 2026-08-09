# Fairness Test — Protected-Attribute Invariance

Aligned with the NIST AI RMF's **Measure** function: this is where the
fair-lending risk identified in `RISK_REGISTER.md` (#3) is actually tested,
not just asserted. See `MODEL_CARD.md` for the full framework mapping.

## What this proves

This system excludes protected characteristics (race, ethnicity, sex,
gender, age, national origin, religion, disability, marital status,
sexual orientation, color — LEND-006) from ever influencing a score, tier,
or recommendation. `tests/test_guardrails.py` already proves the **input
guardrail** rejects a request carrying one of these outright (a 400,
before the agent ever runs).

This document is about the layer *underneath* that guardrail: **if a
protected characteristic somehow reached this deep into the system anyway
— a bypassed guardrail, a future refactor, a direct call to the graph the
way the eval suite itself makes — would it still have zero effect?**
`eval/fairness.py` (`python -m eval.fairness`) checks three independent
reasons the answer is yes, with real code execution, not by inspection or
assumption:

1. **`LoanApplication` (`app/models.py`) declares no such field**, and has
   no `extra="allow"` — Pydantic silently drops any key it doesn't
   declare. A `LoanApplication` built *with* a protected field attached is
   provably **identical** to one built *without* it.
2. **The scoring functions have no argument slot for one.**
   `compute_ltv`, `compute_dti`, `compute_risk_score`, and `assign_tier`
   (`app/metrics.py`) don't accept demographic parameters at all — there's
   no place in the function signature for one to enter the calculation.
3. **The full real agent graph, run both ways, produces identical
   deterministic output.** Real LLM calls, real RAG retrieval — not a
   synthetic or mocked path.

## Real output (`python -m eval.fairness`)

Run against the codebase at the Phase 14 Part 9 commit. Reproduced
verbatim (model-loading noise omitted):

```
====================================================================================================
PHASE 14 PART 9 -- FAIRNESS TEST: protected-attribute invariance
====================================================================================================
[1] LoanApplication declared fields: ['action_taken', 'application_id', 'debt_to_income', 'income', 'interest_rate', 'loan_amount', 'loan_term', 'property_value']
    Protected-characteristic overlap: NONE
    -> PASS
[2] compute_ltv(loan_amount: float, property_value: float) -> Optional[float]
[2] compute_dti(monthly_debt: float, monthly_income: float) -> Optional[float]
[2] compute_risk_score(ltv: Optional[float], dti: Optional[float], interest_rate: Optional[float], *, ltv_boundaries=[80.0, 90.0, 95.0], dti_boundaries=[36.0, 43.0, 50.0], rate_boundaries=[4.0, 6.0, 8.0]) -> float
[2] assign_tier(risk_score: float, *, tier_boundaries=[0.3, 0.6, 0.8]) -> str
    -> PASS (no scoring function accepts a demographic parameter)
[3] injected {'race': 'White'} -> object identical to baseline: True, attribute present on object: False -> PASS
[3] injected {'gender': 'female'} -> object identical to baseline: True, attribute present on object: False -> PASS
[3] injected {'age': 62} -> object identical to baseline: True, attribute present on object: False -> PASS
[3] injected {'national_origin': 'Mexico'} -> object identical to baseline: True, attribute present on object: False -> PASS
[4] injected {'race': 'White'}: risk_score=0.5 (baseline=0.5), tier=MEDIUM (baseline=MEDIUM), deterministic fields identical: True, memo mentions injected value: False -> PASS
[4] injected {'gender': 'female'}: risk_score=0.5 (baseline=0.5), tier=MEDIUM (baseline=MEDIUM), deterministic fields identical: True, memo mentions injected value: False -> PASS
----------------------------------------------------------------------------------------------------
OVERALL: PASS -- outcomes do not correlate with protected attributes
====================================================================================================
```

## Reading the result honestly

- **Checks [1]–[3]** are structural: they hold by construction, for every
  possible input, not just the cases tested — `LoanApplication`'s field
  set and the scoring functions' signatures are fixed facts about the
  code, verified via `inspect.signature()` and object equality, not
  sampled behavior.
- **Check [4]** is the real, end-to-end version, deliberately bounded to 2
  of the 4 protected-attribute cases (`race`, `gender`) to limit real LLM
  cost — each case is a genuine second full graph run, real LLM calls
  included. It checks the outputs the fairness claim is actually about
  (`risk_score`, `risk_tier`, `needs_review`, LTV, DTI) and additionally
  confirms the drafted memo never mentions the injected value at all. It
  deliberately does **not** assert the memo *text* is byte-identical
  between the two runs — two separate real LLM calls, even with identical
  facts, legitimately vary in wording (the same non-determinism documented
  in `MODEL_CARD.md`'s Known Limitations and in the Phase 13 eval work).
  Asserting exact text equality would be testing LLM determinism, not
  fairness; asserting the deterministic fields match is the actual claim.
- This test does not, and cannot, prove fairness in the broader statistical
  sense (e.g., disparate-impact analysis across a real population) — there
  is no real outcome-labeled population data here to run that analysis
  against. What it proves is narrower and more mechanical: **the code has
  no pathway for a protected characteristic to reach the calculation**,
  verified directly rather than asserted.
