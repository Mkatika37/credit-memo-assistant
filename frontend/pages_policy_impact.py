"""
Policy Impact page (Phase 12, uses Phase 11 Part B).

No credit logic here -- this only calls GET /policy-thresholds and
POST /policy-impact and renders the response. Every score, tier comparison,
and dollar figure shown was computed server-side by app/metrics.py and
app/policy_impact.py.
"""

import pandas as pd
import requests
import streamlit as st

from common import (
    API_URL,
    STATUS_HEX,
    api_error_banner,
    render_hero,
    tier_style,
)


def _kpi_card(label: str, value: str, sub: str = "", color: str = None) -> str:
    color_style = f"color:{color};" if color else ""
    return (
        '<div class="kpi-card">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value" style="{color_style}">{value}</div>'
        f'<div class="kpi-sub">{sub}</div>'
        '</div>'
    )


def _load_thresholds():
    resp = requests.get(f"{API_URL}/policy-thresholds", timeout=15)
    resp.raise_for_status()
    return resp.json()["default_policy"]


def render() -> None:
    render_hero(
        "Phase 11 Part B · policy-diff engine",
        "⚖️ Policy Impact",
        "Simulate a tightened DTI or LTV threshold against the current portfolio. "
        "Re-scoring is deterministic Python — the same engine that scores a new "
        "application — run once per loan under the new threshold and compared "
        "against its current tier.",
    )

    try:
        default_policy = _load_thresholds()
    except requests.exceptions.RequestException as exc:
        api_error_banner(exc)
        return

    current_dti_limit = default_policy["dti_boundaries"][1]   # 43%, LEND-002
    current_ltv_threshold = default_policy["ltv_boundaries"][2]  # 95%, LEND-001

    st.markdown('<div class="section-label">Specify a policy change</div>', unsafe_allow_html=True)
    with st.container(border=True):
        c1, c2 = st.columns(2)
        with c1:
            new_dti_limit = st.slider(
                "New DTI qualified-mortgage limit (%)",
                min_value=20.0, max_value=50.0, value=current_dti_limit, step=0.5,
                help=f"Currently {current_dti_limit:.0f}% (LEND-002).",
            )
        with c2:
            new_ltv_threshold = st.slider(
                "New LTV high-risk threshold (%)",
                min_value=70.0, max_value=100.0, value=current_ltv_threshold, step=0.5,
                help=f"Currently {current_ltv_threshold:.0f}% (LEND-001).",
            )

        with st.expander("Or describe the change in plain English instead"):
            instruction = st.text_input(
                "e.g. \"Tighten DTI limit from 43% to 40%\"",
                key="policy_instruction",
                placeholder="Leave blank to use the sliders above",
            )

        run_clicked = st.button("▶ Run Impact Analysis", type="primary", use_container_width=True)

    if not run_clicked:
        if not st.session_state.get("policy_impact_result"):
            st.markdown(
                """
                <div class="empty-state">
                    <div class="big">⚖️</div>
                    Adjust a threshold (or describe a change) above, then hit
                    <strong>Run Impact Analysis</strong>.
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            _render_result(st.session_state["policy_impact_result"])
        return

    body = {}
    if instruction.strip():
        body = {"instruction": instruction.strip()}
    else:
        changes = {}
        if abs(new_dti_limit - current_dti_limit) > 1e-9:
            changes["dti_qm_limit"] = new_dti_limit
        if abs(new_ltv_threshold - current_ltv_threshold) > 1e-9:
            changes["ltv_high_risk_threshold"] = new_ltv_threshold
        if not changes:
            st.warning("Move a slider (or describe a change) before running the analysis — nothing changed yet.")
            return
        body = {"changes": changes}

    with st.spinner("Re-scoring the portfolio and drafting the impact report..."):
        try:
            resp = requests.post(f"{API_URL}/policy-impact", json=body, timeout=90)
            resp.raise_for_status()
            result = resp.json()
            st.session_state["policy_impact_result"] = result
        except requests.exceptions.RequestException as exc:
            api_error_banner(exc)
            return

    _render_result(result)


def _render_result(result: dict) -> None:
    summary = result.get("summary")
    if not summary:
        st.warning(result.get("report", "No simulation was run for this instruction."))
        return

    st.write("")
    st.markdown('<div class="section-label">Impact — before vs. after</div>', unsafe_allow_html=True)
    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(_kpi_card("Total loans checked", f"{summary['total_loans']:,}"), unsafe_allow_html=True)
    k2.markdown(
        _kpi_card(
            "Loans newly flagged", f"{summary['loans_newly_flagged']:,}",
            color=STATUS_HEX["serious"],
        ),
        unsafe_allow_html=True,
    )
    k3.markdown(
        _kpi_card(
            "Exposure newly flagged", f"${summary['exposure_newly_flagged']:,.0f}",
            color=STATUS_HEX["critical"],
        ),
        unsafe_allow_html=True,
    )
    k4.markdown(
        _kpi_card("Loans improved", f"{summary['loans_improved']:,}", color=STATUS_HEX["good"]),
        unsafe_allow_html=True,
    )

    if summary["tier_transitions"]:
        st.write("")
        st.markdown("**Tier transitions**")
        chips = "".join(
            f"<span class='tier-chip' style='margin:3px 6px 3px 0;"
            f"border-color:{STATUS_HEX[tier_style(t['to'])['status']]};"
            f"color:{STATUS_HEX[tier_style(t['to'])['status']]};'>"
            f"{t['from']} → {t['to']} · {t['count']}</span>"
            for t in summary["tier_transitions"]
        )
        st.markdown(chips, unsafe_allow_html=True)

    if summary["driving_segments"]:
        st.write("")
        st.markdown("**What's driving it**")
        for seg in summary["driving_segments"]:
            lo, hi = seg["band"]
            st.caption(
                f"`{seg['threshold']}` moved {seg['old_value']:g} → {seg['new_value']:g} — "
                f"{seg['loans_in_band']:,} loans have {seg['metric']} in ({lo:g}, {hi:g}]; "
                f"{seg['newly_flagged_in_band']:,} of those were newly flagged as a direct result."
            )

    newly_flagged = [r for r in result["results"] if r["newly_flagged"]]
    if newly_flagged:
        st.write("")
        st.markdown(f"**Newly-flagged loans ({len(newly_flagged)})**")
        df = pd.DataFrame(newly_flagged)[[
            "application_id", "old_tier", "new_tier", "ltv", "dti", "loan_amount",
        ]].rename(columns={
            "application_id": "Application", "old_tier": "Old tier", "new_tier": "New tier",
            "ltv": "LTV (%)", "dti": "DTI (%)", "loan_amount": "Loan amount ($)",
        })
        st.dataframe(
            df.style.format({"LTV (%)": "{:.1f}", "DTI (%)": "{:.1f}", "Loan amount ($)": "{:,.0f}"}),
            use_container_width=True, hide_index=True, height=min(360, 45 + 35 * len(df)),
        )

    st.write("")
    st.markdown("**📄 Impact Report**")
    with st.container(border=True):
        st.markdown(result.get("report", "_No report generated._"))
