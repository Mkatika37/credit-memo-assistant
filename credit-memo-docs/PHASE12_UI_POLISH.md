# PHASE12_UI_POLISH.md — Make the Streamlit UI look like a real financial product

> **Agent: this is Phase 12. Upgrade the existing Streamlit UI (Phase 7.5) to
> look and feel like a real lending/underwriting web application. Still
> Streamlit, still UI-only (calls the API, no logic). Goal: it should look like
> a product a bank employee would use, not a data-science demo.**

## Design direction

Aim for the look of a modern fintech/underwriting dashboard: clean, professional,
trustworthy. Think a lending-ops console, not a toy. Dark or light is fine — pick
one and be consistent.

## Concrete upgrades

### Layout & navigation
- A **sidebar with named sections** (not just an info panel): e.g.
  "New Assessment", "Portfolio", "Policy Impact", "About". Use Streamlit's
  navigation (pages or a radio/option menu) so it feels like an app with areas.
- A clear **top header/banner** with the product name and a subtle logo/emblem.

### New Assessment page (the current form, upgraded)
- Group inputs in a clean card with section labels.
- Keep the preset example buttons (clean / borderline / high-risk).
- On result: show a **prominent risk-tier badge**, **metric cards** (LTV, DTI)
  with subtle color coding, the **memo in a well-formatted document-style card**,
  cited policies as **tags/chips**, and a clear **review banner** for HIGH/CRITICAL.
- If evidence gathering (Phase 10) ran, show a **"Supporting evidence" section**
  listing which documents were reviewed and any discrepancies found, styled as
  an underwriter would see them.

### Portfolio page (uses Phase 11 data)
- A **table of the scored portfolio** with tier badges, sortable/filterable by
  tier, DTI, LTV.
- Summary **KPI cards** at the top: total loans, total exposure, count by tier.
- A simple **chart** (tier distribution) using Streamlit's built-in charts.

### Policy Impact page (uses Phase 11)
- Controls to **specify a policy change** (e.g. sliders/inputs for new DTI and
  LTV thresholds).
- A **"Run Impact Analysis"** button.
- Results: **before/after KPI cards** (how many loans change tier, exposure
  affected), a **highlighted list** of newly-flagged loans, and the **drafted
  impact report** in a document-style card.

### Visual polish (Streamlit techniques)
- Use `st.columns`, `st.container`, `st.metric`, `st.tabs`, and custom CSS via
  `st.markdown(..., unsafe_allow_html=True)` for cards, badges, and spacing.
- Consistent color system for tiers: LOW green, MEDIUM amber, HIGH orange,
  CRITICAL red — used for badges, metrics, and table rows.
- Readable typography, generous spacing, section dividers. Avoid the default
  cramped look.
- A small footer noting it's a decision-support tool; a human underwriter makes
  the final decision (reinforces the honest framing).

## Hard rule (unchanged)

The UI still calls the FastAPI backend for everything and contains **no credit
logic, math, or LLM calls**. It reads results and presents them beautifully. Say
this if asked: "the frontend is purely presentation; all reasoning is in the API."

## Definition of done

- The app has clear sections (New Assessment, Portfolio, Policy Impact).
- It looks like a professional lending console, not a default Streamlit script.
- All three flows work end-to-end against the API.
- Tier color-coding is consistent throughout.
- The human-in-the-loop message is visible.

## Honest note

Looking polished doesn't add capability — it adds credibility and demo impact.
Don't let the nicer UI imply features the backend doesn't have. And only claim
the Portfolio/Policy-Impact pages if Phase 11 is actually built behind them.
