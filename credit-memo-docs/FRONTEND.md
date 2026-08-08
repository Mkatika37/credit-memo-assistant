# FRONTEND.md — Streamlit UI

> **Agent: build this in Phase 7.5, AFTER the FastAPI service (Phase 7) works.
> The UI is a front door only — it calls the API and displays results. It must
> NOT contain any credit logic, math, or LLM calls. All of that stays in the
> backend.**

## Purpose

A clean single-page Streamlit app where a user enters a loan application, clicks
a button, and sees a professional credit memo. This is the demo surface — it
should look good and be effortless to show.

## Hard rule

The UI **only calls the FastAPI `/score` endpoint** (via httpx/requests) and
renders the response. No LTV/DTI math, no risk logic, no LLM in the frontend.
This keeps the architecture clean: UI → API → agent. Be ready to say that.

## Layout (single page)

1. **Title + one-line description** at the top.
   "AI Credit Memo Assistant — enter a mortgage application to generate a
   policy-grounded credit memo."

2. **Input form** (number inputs):
   - Loan Amount ($)
   - Property Value ($)
   - Annual Income ($)
   - Interest Rate (%)
   - Loan Term (months) — optional
   - A **"Generate Credit Memo"** button.

3. **Preset example buttons** (above or beside the form) that fill the inputs
   instantly — this makes the demo one click:
   - **"Clean application"** — a safe, mid-tier loan (LTV ~70%, DTI ~30%).
   - **"Borderline"** — near a tier boundary (LTV ~90%, DTI ~44%).
   - **"High-risk"** — LTV ~96%, DTI ~52% (triggers review flag).

4. **Results area** (shown after Generate):
   - **Risk tier badge** — colored: LOW green, MEDIUM yellow, HIGH orange,
     CRITICAL red.
   - **Computed metrics** — LTV and DTI shown clearly (e.g. as metric cards).
   - **The credit memo** — the drafted prose, in a readable card/box.
   - **Cited policies** — the LEND-XXX IDs the memo relied on.
   - **Review banner** — if needs_review is true, a visible
     "⚠ Flagged for human underwriter review" banner. Reinforce that the system
     never approves/denies — a human decides.

## Behavior

- On Generate (or a preset click that auto-submits), POST the inputs to the API,
  show a spinner while waiting, then render the results.
- Handle errors gracefully — if the API is down or returns an error, show a
  friendly message, don't crash.
- Read the API base URL from an env var (API_URL, default
  http://localhost:8000) so it works locally and when containerized.

## Run

```
streamlit run frontend/app.py
```
(The FastAPI backend must be running first.)

## Honest note

The UI adds no capability — it makes the existing backend usable and
demo-friendly. Don't claim it does anything the API doesn't. If you list
Streamlit on your resume for this project, make sure this phase is actually built.
