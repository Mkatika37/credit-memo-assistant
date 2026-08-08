# HMDA_DATA.md — Real lending data guide

> **Agent: use this to obtain and shape the real loan data. Do not fabricate
> loan records — download or sample from the real HMDA dataset.**

## What HMDA is

HMDA (Home Mortgage Disclosure Act) data is **real, public, free** U.S. mortgage
application data published by the CFPB. Every year, lenders report their mortgage
applications and outcomes. It is the legitimate real dataset for this project.

## Where to get it

- CFPB HMDA data browser: **https://ffiec.cfpb.gov/data-browser/**
- Download a filtered CSV (recommended: one state, one year, to keep it small —
  e.g. Virginia, most recent available year).
- The data browser lets you filter by state/year and export CSV directly.

**Human step (you, not the agent):** download one filtered CSV and place it at
`data/hmda_raw.csv`. The agent then samples/cleans it into `data/hmda_sample.csv`.

## Fields we use (map these; ignore the rest)

HMDA has ~100 columns. We only need a handful. Map to LoanApplication:

| Our field         | HMDA source (typical)         | Notes |
|-------------------|-------------------------------|-------|
| loan_amount       | `loan_amount`                 | dollars |
| property_value    | `property_value`              | dollars; needed for LTV |
| income            | `income`                      | applicant income (often in thousands — verify units) |
| interest_rate     | `interest_rate`               | may be blank on denied apps |
| loan_term         | `loan_term`                   | months |
| debt_to_income    | `debt_to_income_ratio`        | HMDA gives a banded DTI; can use directly or recompute |
| action_taken      | `action_taken`                | outcome (approved/denied) — for context only |

## Important handling rules

1. **Missing values are normal.** Denied applications often lack rate/term.
   Ingestion must validate and **skip or flag** incomplete rows, not crash.
2. **Units vary.** HMDA income is sometimes in thousands; property_value and
   loan_amount in dollars. Verify and normalize during ingestion.
3. **Banded fields.** Some HMDA fields are ranges/bands, not exact numbers.
   Where we need an exact value (LTV), derive from loan_amount / property_value.
4. **DO NOT use demographic fields** (race, ethnicity, sex) in any credit
   calculation or memo. They exist in HMDA for fair-lending oversight — using
   them to influence a decision is exactly what we must not do. Ingestion should
   not even carry them into LoanApplication.

## Sampling for development

For fast dev/test, sample a few thousand rows with valid loan_amount,
property_value, and income (enough to compute LTV and DTI). Persist the cleaned
sample to `data/hmda_sample.csv` and use that for the pipeline; keep the raw file
out of git (add to `.gitignore`).

## Honest scope note (put this in the README)

HMDA gives application-level data but **not** full underwriting data (no credit
score, no full liability schedule, no eventual default outcome). So this project
does **explainable, rule-based credit assessment** on real application data — it
does not train or claim a default-prediction model. State this plainly.
