"""
New Assessment page (Phase 7.5, upgraded in Phase 12).

No credit logic here -- this only posts to POST /memo and renders the
response, same contract as the original single-page app.
"""

import requests
import streamlit as st

from common import (
    API_URL,
    DTI_BANDS,
    DTI_CAPTIONS,
    LTV_BANDS,
    LTV_CAPTIONS,
    SCORE_BANDS,
    STATUS_HEX,
    api_error_banner,
    render_hero,
    render_meter,
    tier_badge_html,
    tier_style,
)

PRESETS = {
    "clean": dict(
        loan_amount=280000.0, property_value=400000.0, income=120000.0,
        interest_rate=3.75, debt_to_income=30.0, loan_term=360.0, application_id="",
    ),
    "borderline": dict(
        loan_amount=360000.0, property_value=400000.0, income=100000.0,
        interest_rate=5.5, debt_to_income=44.0, loan_term=360.0, application_id="",
    ),
    "high_risk": dict(
        loan_amount=480000.0, property_value=500000.0, income=70000.0,
        interest_rate=8.0, debt_to_income=52.0, loan_term=360.0, application_id="",
    ),
    # A real applicant from the Phase 11 portfolio with a known appraisal
    # discrepancy (see PHASE10_EVIDENCE.md's proof cases) -- setting a real
    # application_id is what lets gather_evidence actually pull documents.
    "evidence_demo": dict(
        loan_amount=605000.0, property_value=615000.0, income=148000.0,
        interest_rate=6.125, debt_to_income=46.0, loan_term=360.0, application_id="VA-000260",
    ),
}

DEFAULTS = dict(
    loan_amount=300000.0, property_value=400000.0, income=100000.0,
    interest_rate=5.0, debt_to_income=36.0, loan_term=360.0, application_id="",
)


def _apply_preset(name: str) -> None:
    for field, value in PRESETS[name].items():
        st.session_state[field] = value
    st.session_state["auto_submit"] = True


def render() -> None:
    for field, value in DEFAULTS.items():
        st.session_state.setdefault(field, value)
    st.session_state.setdefault("auto_submit", False)
    st.session_state.setdefault("last_result", None)
    st.session_state.setdefault("last_error", None)

    render_hero(
        "Agentic underwriting demo",
        "🧾 New Assessment",
        "Enter a mortgage application to generate a policy-grounded credit memo. "
        "The metrics are computed in deterministic Python, the memo is LLM-drafted "
        "strictly from those computed facts, and a human underwriter always makes "
        "the final decision.",
    )

    st.markdown('<div class="section-label">Try an example</div>', unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns(4)
    c1.button("✅ Clean application", on_click=_apply_preset, args=("clean",), use_container_width=True)
    c2.button("⚖️ Borderline", on_click=_apply_preset, args=("borderline",), use_container_width=True)
    c3.button("🚩 High-risk", on_click=_apply_preset, args=("high_risk",), use_container_width=True)
    c4.button(
        "🔍 Evidence demo", on_click=_apply_preset, args=("evidence_demo",), use_container_width=True,
        help="A real applicant (VA-000260) with a known appraisal discrepancy — shows the "
             "Supporting Evidence section actually pulling and cross-checking documents.",
    )

    st.write("")
    left, right = st.columns([0.42, 0.58], gap="large")

    with left:
        st.markdown('<div class="section-label">Application details</div>', unsafe_allow_html=True)
        with st.container(border=True):
            with st.form("loan_form"):
                fa, fb = st.columns(2)
                with fa:
                    st.number_input("Loan Amount ($)", min_value=0.0, step=1000.0, key="loan_amount")
                    st.number_input("Annual Income ($)", min_value=0.0, step=1000.0, key="income")
                    st.number_input("Debt-to-Income (%)", min_value=0.0, step=0.5, key="debt_to_income")
                with fb:
                    st.number_input("Property Value ($)", min_value=0.0, step=1000.0, key="property_value")
                    st.number_input("Interest Rate (%)", min_value=0.0, step=0.05, key="interest_rate")
                    st.number_input("Loan Term (months)", min_value=0.0, step=12.0, key="loan_term")
                st.text_input(
                    "Application ID (optional)", key="application_id",
                    help="Link this assessment to an existing portfolio applicant "
                         "(e.g. VA-000260) to enable Phase 10 supporting-evidence "
                         "gathering. Leave blank for a brand-new hypothetical application.",
                )
                submitted = st.form_submit_button(
                    "Generate Credit Memo", use_container_width=True, type="primary"
                )

    trigger = submitted or st.session_state.get("auto_submit", False)
    st.session_state["auto_submit"] = False

    if trigger:
        payload = {
            "application_id": st.session_state["application_id"].strip() or None,
            "loan_amount": st.session_state["loan_amount"],
            "property_value": st.session_state["property_value"],
            "income": st.session_state["income"],
            "interest_rate": st.session_state["interest_rate"],
            "loan_term": st.session_state["loan_term"],
            "debt_to_income": st.session_state["debt_to_income"],
            "action_taken": "1",
        }
        with st.spinner("Computing metrics, retrieving policy, gathering evidence, and drafting the memo..."):
            try:
                resp = requests.post(f"{API_URL}/memo", json=payload, timeout=90)
                resp.raise_for_status()
                st.session_state["last_result"] = resp.json()
                st.session_state["last_error"] = None
            except requests.exceptions.RequestException as exc:
                st.session_state["last_error"] = str(exc)
                st.session_state["last_result"] = None

    with right:
        st.markdown('<div class="section-label">Result</div>', unsafe_allow_html=True)
        with st.container(border=True):
            if st.session_state["last_error"]:
                api_error_banner(st.session_state["last_error"])
            elif st.session_state["last_result"]:
                _render_result(st.session_state["last_result"])
            else:
                st.markdown(
                    """
                    <div class="empty-state">
                        <div class="big">👈</div>
                        Fill in the application details or click a preset above,
                        then hit <strong>Generate Credit Memo</strong>.
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


def _render_result(result: dict) -> None:
    tier = result.get("risk_tier", "UNKNOWN")
    style = tier_style(tier)
    st.markdown(tier_badge_html(tier), unsafe_allow_html=True)

    metrics = (result.get("audit") or {}).get("metrics") or {}
    ltv, dti = metrics.get("ltv"), metrics.get("dti")
    risk_score = result.get("risk_score")

    meters_html = '<div class="meter-row">' + "".join([
        render_meter("Loan-to-value", ltv, "%", LTV_BANDS, 120, caption_map=LTV_CAPTIONS),
        render_meter("Debt-to-income", dti, "%", DTI_BANDS, 65, caption_map=DTI_CAPTIONS),
        render_meter(
            "Risk score", risk_score, "", SCORE_BANDS, 1.0, value_fmt="{:.2f}",
            caption_map={style["status"]: f"{style['icon']} {tier.title()} tier"},
            status_override=style["status"],
        ),
    ]) + "</div>"
    st.markdown(meters_html, unsafe_allow_html=True)

    if result.get("needs_review"):
        st.warning(
            "⚠ Flagged for human underwriter review. This system never "
            "approves or denies a loan — a human makes the final decision."
        )

    st.markdown("**📄 Credit Memo**")
    with st.container(border=True):
        st.markdown(result.get("memo", "_No memo generated._"))
    st.markdown(
        f"<div class='duration-note'>Drafted in {result.get('duration_ms', 0):.0f} ms "
        f"· request {result.get('request_id', '')[:8]}</div>",
        unsafe_allow_html=True,
    )

    policies = (result.get("audit") or {}).get("policies") or []
    if policies:
        st.markdown("**Cited policies**")
        chips = "".join(
            f"<span class='policy-chip'>{p.split(']')[0].strip('[') if ']' in p else p}</span>"
            for p in policies
        )
        st.markdown(chips, unsafe_allow_html=True)
        with st.expander("Full policy text"):
            for p in policies:
                st.markdown(f"- {p}")

    # Phase 10: if the case was borderline/high on LTV or DTI, gather_evidence
    # pulled supporting documents and cross-checked them deterministically.
    # evidence_gathered can also hold a skip/unavailable NOTE rather than an
    # actual document (e.g. no application_id was given) -- only entries
    # shaped "doc_type (reason: ...)" are real pulls; distinguish the two so
    # a skip note never gets displayed as if it were a reviewed document.
    evidence = result.get("evidence_gathered") or []
    discrepancies = result.get("discrepancies") or []
    docs_reviewed = [e for e in evidence if " (reason:" in e]
    other_notes = [e for e in evidence if " (reason:" not in e]
    if evidence:
        st.markdown("**🔍 Supporting evidence**")
        with st.container(border=True):
            if docs_reviewed:
                st.markdown("Documents reviewed:")
                chips = "".join(
                    f"<span class='doc-chip'>{doc.split(' (')[0]}</span>" for doc in docs_reviewed
                )
                st.markdown(chips, unsafe_allow_html=True)

                confidence = result.get("evidence_confidence")
                if confidence is not None:
                    conf_status = "good" if confidence >= 0.9 else ("warning" if confidence >= 0.7 else "critical")
                    st.markdown(
                        f"<div class='duration-note' style='margin-top:0.6rem;'>"
                        f"Evidence confidence: "
                        f"<span style='color:{STATUS_HEX[conf_status]}; font-weight:700;'>{confidence:.0%}</span>"
                        f"</div>",
                        unsafe_allow_html=True,
                    )

                if discrepancies:
                    st.markdown("<div style='margin-top:0.8rem;'></div>", unsafe_allow_html=True)
                    for d in discrepancies:
                        st.error(
                            f"**Discrepancy — {d.get('field')}** (via `{d.get('document')}`): "
                            f"stated **{d.get('stated'):,.0f}**, verified **{d.get('verified'):,.0f}** "
                            f"({d.get('delta_pct')}% lower). "
                            f"{d.get('recomputed_metric', '').upper()} recomputed on the verified figure: "
                            f"{d.get('original_metric_value'):.2f} → {d.get('recomputed_metric_value'):.2f}."
                        )
                else:
                    st.success("No discrepancies found — documents reviewed are consistent with the application.")

            for note in other_notes:
                st.info(note)

    notes = result.get("investigation_notes") or []
    if notes:
        with st.expander(f"🔎 Agent investigation notes ({len(notes)})"):
            for note in notes:
                st.markdown(f"- {note}")
