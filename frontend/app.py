"""
AI Credit Memo Assistant — Streamlit demo surface.

This UI contains NO credit logic. It only calls the FastAPI backend's
POST /memo endpoint and renders the response. All LTV/DTI math, risk
scoring, RAG retrieval, and LLM drafting happen server-side.
"""

import os

import requests
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")

# Fixed status palette (mode-invariant — same hex in light and dark).
STATUS_HEX = {
    "good": "#0ca30c",
    "warning": "#fab219",
    "serious": "#ec835a",
    "critical": "#d03b3b",
}

TIER_STYLES = {
    "LOW":      {"status": "good",     "icon": "🟢", "label": "Low risk"},
    "MEDIUM":   {"status": "warning",  "icon": "🟡", "label": "Medium risk"},
    "HIGH":     {"status": "serious",  "icon": "🟠", "label": "High risk"},
    "CRITICAL": {"status": "critical", "icon": "🔴", "label": "Critical risk"},
}

# Threshold bands mirror the cut points in app/metrics.py, so the meters show
# the same zones the deterministic scorer actually uses — not invented ones.
LTV_BANDS = [(80, "good"), (90, "warning"), (95, "serious"), (120, "critical")]
DTI_BANDS = [(36, "good"), (43, "warning"), (50, "serious"), (65, "critical")]
SCORE_BANDS = [(0.30, "good"), (0.60, "warning"), (0.80, "serious"), (1.0, "critical")]

LTV_CAPTIONS = {
    "good": "Within conforming limit (≤80% LTV)",
    "warning": "Above 80% — mortgage insurance likely required",
    "serious": "Above 90% — elevated leverage",
    "critical": "Above 95% — maximum leverage tier",
}
DTI_CAPTIONS = {
    "good": "Within standard qualifying limit (≤36% DTI)",
    "warning": "Above 36% — approaching QM threshold",
    "serious": "Above 43% — exceeds standard QM limit",
    "critical": "Above 50% — high debt burden",
}


def _zone_for(value: float, bands: list) -> str:
    for upper, status in bands:
        if value <= upper:
            return status
    return bands[-1][1]


def render_meter(
    label: str, value, unit: str, bands: list, display_max: float,
    value_fmt: str = "{:.1f}", caption_map: dict | None = None, status_override: str | None = None,
) -> str:
    if value is None:
        return (
            f'<div class="meter"><div class="meter-head">'
            f'<span class="meter-label">{label}</span>'
            f'<span class="meter-value" style="color:var(--text-muted)">N/A</span>'
            f'</div></div>'
        )
    # status_override lets a caller hand in ground truth (e.g. the backend's
    # own risk tier) rather than recomputing it — assign_tier in
    # app/metrics.py uses strict "<" cutoffs, so a value sitting exactly on a
    # boundary can otherwise land one zone off from the tier already shown
    # elsewhere on the page.
    status = status_override or _zone_for(value, bands)
    color = STATUS_HEX[status]
    pct = max(0.0, min(value / display_max, 1.0)) * 100

    segments, prev = [], 0.0
    for upper, seg_status in bands:
        capped = min(upper, display_max)
        width = max(capped - prev, 0.0) / display_max * 100
        if width > 0:
            segments.append(f'<span style="width:{width:.2f}%;background:{STATUS_HEX[seg_status]}26;"></span>')
        prev = capped
        if prev >= display_max:
            break

    caption = (caption_map or {}).get(status, "")
    caption_html = (
        f'<div class="meter-foot"><span class="zone-dot" style="background:{color}"></span>{caption}</div>'
        if caption else ""
    )
    # Deliberately no leading whitespace / newlines: Streamlit's st.markdown
    # runs a CommonMark pass before the raw-HTML passthrough, and a 4-space
    # indented line anywhere in the fragment gets read as a code block.
    return (
        '<div class="meter">'
        '<div class="meter-head">'
        f'<span class="meter-label">{label}</span>'
        f'<span class="meter-value" style="color:{color}">{value_fmt.format(value)}{unit}</span>'
        '</div>'
        '<div class="meter-track">'
        f'<div class="meter-zones">{"".join(segments)}</div>'
        f'<div class="meter-marker" style="left:{pct:.2f}%; background:{color}; box-shadow:0 0 0 3px {color}40;"></div>'
        '</div>'
        f'{caption_html}'
        '</div>'
    )

PRESETS = {
    "clean": dict(
        loan_amount=280000.0, property_value=400000.0, income=120000.0,
        interest_rate=3.75, debt_to_income=30.0, loan_term=360.0,
    ),
    "borderline": dict(
        loan_amount=360000.0, property_value=400000.0, income=100000.0,
        interest_rate=5.5, debt_to_income=44.0, loan_term=360.0,
    ),
    "high_risk": dict(
        loan_amount=480000.0, property_value=500000.0, income=70000.0,
        interest_rate=8.0, debt_to_income=52.0, loan_term=360.0,
    ),
}

DEFAULTS = dict(
    loan_amount=300000.0, property_value=400000.0, income=100000.0,
    interest_rate=5.0, debt_to_income=36.0, loan_term=360.0,
)


def apply_preset(name: str) -> None:
    for field, value in PRESETS[name].items():
        st.session_state[field] = value
    st.session_state["auto_submit"] = True


st.set_page_config(page_title="AI Credit Memo Assistant", page_icon="🏦", layout="wide")

for field, value in DEFAULTS.items():
    st.session_state.setdefault(field, value)
st.session_state.setdefault("auto_submit", False)
st.session_state.setdefault("last_result", None)
st.session_state.setdefault("last_error", None)

# --------------------------------------------------------------------------- #
# Styling
# --------------------------------------------------------------------------- #
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

    :root {
        --text-secondary: #52514e;
        --text-muted: #898781;
        --border-hairline: rgba(11,11,11,0.10);
        --track-bg: #eeeeec;
        --card-glow: rgba(76, 29, 149, 0.10);
    }
    @media (prefers-color-scheme: dark) {
        :root {
            --text-secondary: #c3c2b7;
            --text-muted: #898781;
            --border-hairline: rgba(255,255,255,0.12);
            --track-bg: #2c2c2a;
            --card-glow: rgba(124, 58, 237, 0.18);
        }
    }

    html, body, [class*="css"] {
        font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }

    .block-container { padding-top: 2rem; max-width: 1180px; }

    .hero {
        background: linear-gradient(135deg, #4338ca 0%, #7c3aed 55%, #a21caf 100%);
        padding: 2.1rem 2.4rem;
        border-radius: 18px;
        color: #ffffff;
        margin-bottom: 1.6rem;
        box-shadow: 0 12px 28px rgba(76, 29, 149, 0.28);
        position: relative;
        overflow: hidden;
    }
    .hero::after {
        content: "";
        position: absolute; inset: 0;
        background: radial-gradient(circle at 88% -10%, rgba(255,255,255,0.22), transparent 55%);
        pointer-events: none;
    }
    .hero .eyebrow {
        display: inline-block; padding: 4px 12px; border-radius: 999px;
        background: rgba(255,255,255,0.16); font-size: 0.72rem; font-weight: 700;
        letter-spacing: 0.08em; text-transform: uppercase; margin-bottom: 0.75rem;
    }
    .hero h1 { margin: 0 0 0.4rem 0; font-size: 2rem; font-weight: 800; letter-spacing: -0.02em; }
    .hero p { margin: 0; opacity: 0.92; font-size: 1rem; max-width: 680px; line-height: 1.5; }

    .section-label {
        font-size: 0.75rem; font-weight: 700; text-transform: uppercase;
        letter-spacing: 0.07em; opacity: 0.55; margin: 0.2rem 0 0.6rem 2px;
    }

    div[data-testid="stButton"] button {
        border-radius: 10px;
        font-weight: 600;
        transition: transform 0.12s ease, box-shadow 0.12s ease;
    }
    div[data-testid="stButton"] button:hover {
        transform: translateY(-1px);
        box-shadow: 0 6px 14px var(--card-glow);
    }
    div[data-testid="stFormSubmitButton"] button {
        border-radius: 10px;
        font-weight: 700;
        padding-top: 0.6rem;
        padding-bottom: 0.6rem;
        transition: transform 0.12s ease, box-shadow 0.12s ease;
    }
    div[data-testid="stFormSubmitButton"] button:hover {
        transform: translateY(-1px);
        box-shadow: 0 8px 18px var(--card-glow);
    }

    div[data-testid="stVerticalBlockBorderWrapper"] {
        border-radius: 14px !important;
    }

    .tier-badge {
        display: inline-flex; align-items: center; gap: 8px;
        padding: 7px 18px; border-radius: 999px;
        font-weight: 700; font-size: 0.92rem;
        border: 1.5px solid currentColor;
        margin-bottom: 1.1rem;
    }

    .policy-chip {
        display: inline-block; padding: 5px 13px; margin: 3px 6px 3px 0;
        border-radius: 999px; font-size: 0.8rem; font-weight: 600;
        background: rgba(124, 58, 237, 0.12); color: #9061f9;
        border: 1px solid rgba(124, 58, 237, 0.35);
    }

    .empty-state { text-align: center; padding: 3.2rem 1rem; opacity: 0.55; }
    .empty-state .big { font-size: 2.2rem; margin-bottom: 0.6rem; }

    .duration-note { opacity: 0.55; font-size: 0.8rem; margin-top: 0.4rem; }

    /* --- Meters --- */
    .meter-row { display: flex; gap: 1.6rem; margin-bottom: 1.3rem; flex-wrap: wrap; }
    .meter { flex: 1 1 220px; margin-bottom: 0.2rem; }
    .meter-head {
        display: flex; justify-content: space-between; align-items: baseline;
        margin-bottom: 7px;
    }
    .meter-label {
        font-size: 0.76rem; font-weight: 700; text-transform: uppercase;
        letter-spacing: 0.05em; color: var(--text-secondary);
    }
    .meter-value { font-size: 1.3rem; font-weight: 800; letter-spacing: -0.01em; }
    .meter-track {
        position: relative; height: 10px; border-radius: 999px;
        background: var(--track-bg); overflow: hidden;
    }
    .meter-zones { display: flex; width: 100%; height: 100%; }
    .meter-zones span { height: 100%; }
    .meter-marker {
        position: absolute; top: -3px; width: 4px; height: 16px;
        border-radius: 3px; transform: translateX(-2px);
    }
    .meter-foot {
        display: flex; align-items: center; gap: 6px;
        font-size: 0.78rem; color: var(--text-secondary); margin-top: 7px;
    }
    .zone-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
    </style>
    """,
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------------- #
# Hero
# --------------------------------------------------------------------------- #
st.markdown(
    """
    <div class="hero">
      <div class="eyebrow">Agentic underwriting demo</div>
      <h1>🏦 AI Credit Memo Assistant</h1>
      <p>Enter a mortgage application to generate a policy-grounded credit memo.
      The metrics are computed in deterministic Python, the memo is LLM-drafted
      strictly from those computed facts, and a human underwriter always makes
      the final decision.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.markdown("### ℹ️ How this works")
    st.markdown(
        "- **UI → API → Agent** — this page has no credit logic of its own\n"
        "- LTV, DTI, and the risk tier are computed in plain Python\n"
        "- Cited policies come from a RAG lookup over lending policy docs\n"
        "- The LLM only drafts memo prose from facts already computed\n"
        "- Borderline or incomplete cases trigger an agentic investigation\n"
        "- HIGH / CRITICAL tiers are always flagged for human review"
    )
    st.markdown("---")
    st.caption(f"API endpoint: `{API_URL}`")
    st.caption("Audit trail: `GET /memos`")

# --------------------------------------------------------------------------- #
# Presets
# --------------------------------------------------------------------------- #
st.markdown('<div class="section-label">Try an example</div>', unsafe_allow_html=True)
c1, c2, c3 = st.columns(3)
c1.button("✅ Clean application", on_click=apply_preset, args=("clean",), use_container_width=True)
c2.button("⚖️ Borderline", on_click=apply_preset, args=("borderline",), use_container_width=True)
c3.button("🚩 High-risk", on_click=apply_preset, args=("high_risk",), use_container_width=True)

st.write("")
left, right = st.columns([0.42, 0.58], gap="large")

# --------------------------------------------------------------------------- #
# Left: input form
# --------------------------------------------------------------------------- #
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
            submitted = st.form_submit_button(
                "Generate Credit Memo", use_container_width=True, type="primary"
            )

trigger = submitted or st.session_state.get("auto_submit", False)
st.session_state["auto_submit"] = False

if trigger:
    payload = {
        "loan_amount": st.session_state["loan_amount"],
        "property_value": st.session_state["property_value"],
        "income": st.session_state["income"],
        "interest_rate": st.session_state["interest_rate"],
        "loan_term": st.session_state["loan_term"],
        "debt_to_income": st.session_state["debt_to_income"],
        "action_taken": "1",
    }
    with st.spinner("Computing metrics, retrieving policy, and drafting the memo..."):
        try:
            resp = requests.post(f"{API_URL}/memo", json=payload, timeout=60)
            resp.raise_for_status()
            st.session_state["last_result"] = resp.json()
            st.session_state["last_error"] = None
        except requests.exceptions.RequestException as exc:
            st.session_state["last_error"] = str(exc)
            st.session_state["last_result"] = None

# --------------------------------------------------------------------------- #
# Right: results
# --------------------------------------------------------------------------- #
with right:
    st.markdown('<div class="section-label">Result</div>', unsafe_allow_html=True)
    with st.container(border=True):
        if st.session_state["last_error"]:
            st.error(
                f"Could not reach the credit memo API at {API_URL}.\n\n"
                f"{st.session_state['last_error']}"
            )
        elif st.session_state["last_result"]:
            result = st.session_state["last_result"]
            tier = result.get("risk_tier", "UNKNOWN")
            style = TIER_STYLES.get(tier, {"status": "warning", "icon": "⚪", "label": tier})
            tier_color = STATUS_HEX[style["status"]]

            st.markdown(
                f"<div class='tier-badge' style='color:{tier_color}; "
                f"background:{tier_color}14;'>{style['icon']} {tier} RISK</div>",
                unsafe_allow_html=True,
            )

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

            notes = result.get("investigation_notes") or []
            if notes:
                with st.expander(f"🔎 Agent investigation notes ({len(notes)})"):
                    for note in notes:
                        st.markdown(f"- {note}")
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
