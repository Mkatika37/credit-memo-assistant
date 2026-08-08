"""
Portfolio page (Phase 12, uses Phase 11.1 data).

No credit logic here -- this only calls GET /portfolio and displays/filters
the result. Filtering and sorting below are table presentation, not credit
decisions: nothing here recomputes a metric or a tier.
"""

import pandas as pd
import requests
import streamlit as st

from common import API_URL, STATUS_HEX, api_error_banner, render_hero, tier_style

TIER_ORDER = ["LOW", "MEDIUM", "HIGH", "CRITICAL"]


def _kpi_card(label: str, value: str, sub: str = "", color: str = None) -> str:
    color_style = f"color:{color};" if color else ""
    return (
        '<div class="kpi-card">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-value" style="{color_style}">{value}</div>'
        f'<div class="kpi-sub">{sub}</div>'
        '</div>'
    )


def _tier_bg(tier: str) -> str:
    color = STATUS_HEX[tier_style(tier)["status"]]
    return f"background-color: {color}22; color: {color}; font-weight: 700;"


def render() -> None:
    render_hero(
        "Phase 11 · current book",
        "📊 Portfolio",
        "The scored HMDA applications currently on the book — every loan with "
        "complete underwriting data, run through the same deterministic LTV/DTI/"
        "risk-score engine as a new assessment. This is the population the "
        "Policy Impact page re-scores when a threshold changes.",
    )

    try:
        with st.spinner("Loading portfolio..."):
            resp = requests.get(f"{API_URL}/portfolio", timeout=30)
            resp.raise_for_status()
            data = resp.json()
    except requests.exceptions.RequestException as exc:
        api_error_banner(exc)
        return

    summary = data["summary"]
    loans = data["loans"]
    if not loans:
        st.info(
            "The portfolio is empty. Run `python scripts/build_portfolio.py` "
            "against the backend's database to populate it."
        )
        return

    df = pd.DataFrame(loans)

    # --- KPI row -------------------------------------------------------- #
    k1, k2, k3, k4 = st.columns(4)
    k1.markdown(_kpi_card("Total loans", f"{summary['total_loans']:,}"), unsafe_allow_html=True)
    k2.markdown(
        _kpi_card("Total exposure", f"${summary['total_exposure']:,.0f}"),
        unsafe_allow_html=True,
    )
    critical_count = summary["tier_counts"].get("CRITICAL", 0)
    high_count = summary["tier_counts"].get("HIGH", 0)
    k3.markdown(
        _kpi_card(
            "HIGH + CRITICAL", f"{high_count + critical_count:,}",
            sub="flagged for human review", color=STATUS_HEX["serious"],
        ),
        unsafe_allow_html=True,
    )
    avg_score = df["risk_score"].mean() if "risk_score" in df else None
    k4.markdown(
        _kpi_card("Avg. risk score", f"{avg_score:.2f}" if avg_score is not None else "N/A"),
        unsafe_allow_html=True,
    )

    st.write("")
    tier_cols = st.columns(4)
    for col, tier in zip(tier_cols, TIER_ORDER):
        count = summary["tier_counts"].get(tier, 0)
        style = tier_style(tier)
        color = STATUS_HEX[style["status"]]
        col.markdown(
            _kpi_card(f"{style['icon']} {tier}", f"{count:,}", color=color),
            unsafe_allow_html=True,
        )

    st.write("")
    st.markdown('<div class="section-label">Tier distribution</div>', unsafe_allow_html=True)
    tier_counts_series = pd.Series(
        {tier: summary["tier_counts"].get(tier, 0) for tier in TIER_ORDER}, name="loans"
    )
    st.bar_chart(tier_counts_series, color=STATUS_HEX["warning"])

    # --- Filterable / sortable table ------------------------------------ #
    st.write("")
    st.markdown('<div class="section-label">Loans on the book</div>', unsafe_allow_html=True)

    fc1, fc2, fc3 = st.columns([0.34, 0.33, 0.33])
    with fc1:
        tiers_selected = st.multiselect("Filter by tier", TIER_ORDER, default=TIER_ORDER)
    with fc2:
        dti_max = st.slider("Max DTI (%)", 0, 100, 100)
    with fc3:
        ltv_max = st.slider("Max LTV (%)", 0, 150, 150)

    filtered = df[df["tier"].isin(tiers_selected)]
    if "dti" in filtered:
        filtered = filtered[filtered["dti"].fillna(0) <= dti_max]
    if "ltv" in filtered:
        filtered = filtered[filtered["ltv"].fillna(0) <= ltv_max]

    display_cols = [
        "application_id", "tier", "ltv", "dti", "risk_score",
        "loan_amount", "interest_rate", "current_status",
    ]
    display_df = filtered[display_cols].rename(columns={
        "application_id": "Application", "tier": "Tier", "ltv": "LTV (%)",
        "dti": "DTI (%)", "risk_score": "Risk score", "loan_amount": "Loan amount ($)",
        "interest_rate": "Rate (%)", "current_status": "Status",
    })

    styled = display_df.style.map(_tier_bg, subset=["Tier"]).format({
        "LTV (%)": "{:.1f}", "DTI (%)": "{:.1f}", "Risk score": "{:.2f}",
        "Loan amount ($)": "{:,.0f}", "Rate (%)": "{:.2f}",
    })
    st.caption(f"Showing {len(display_df):,} of {len(df):,} loans — click a column header to sort.")
    st.dataframe(styled, use_container_width=True, hide_index=True, height=420)
