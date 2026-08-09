"""
Shared presentation helpers for the Streamlit UI (Phase 12).

Every page in frontend/ imports from here so the tier palette, meter
rendering, and CSS stay identical across New Assessment / Portfolio /
Policy Impact / About. This module still contains NO credit logic -- it is
purely styling and API-calling plumbing. All numbers it displays come from
the FastAPI backend.
"""

import os

import requests
import streamlit as st
from dotenv import load_dotenv

# The Streamlit process is separate from the FastAPI backend and never
# otherwise loads .env (only app/llm.py did, as a side effect of the
# backend importing it) -- without this, API_KEY below would always read
# as empty and every POST /memo / POST /policy-impact call from the UI
# would go out unauthenticated and get rejected.
load_dotenv()

API_URL = os.getenv("API_URL", "http://localhost:8000")
# Phase 14 Part 3: POST /memo and POST /policy-impact require this header
# server-side now. Read from the same env var the backend checks against.
API_KEY = os.getenv("API_KEY", "")

# Fixed status palette (mode-invariant -- same hex in light and dark).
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
# the same zones the deterministic scorer actually uses -- not invented ones.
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


def tier_style(tier: str) -> dict:
    return TIER_STYLES.get(tier, {"status": "warning", "icon": "⚪", "label": tier or "UNKNOWN"})


def tier_badge_html(tier: str, extra_label: str = "") -> str:
    style = tier_style(tier)
    color = STATUS_HEX[style["status"]]
    label = f"{tier} RISK{extra_label}"
    return (
        f"<div class='tier-badge' style='color:{color}; background:{color}14;'>"
        f"{style['icon']} {label}</div>"
    )


def tier_chip_html(tier: str) -> str:
    """Small inline badge for table-like contexts (portfolio rows, lists)."""
    style = tier_style(tier)
    color = STATUS_HEX[style["status"]]
    return (
        f"<span class='tier-chip' style='color:{color}; background:{color}1f; "
        f"border-color:{color}55;'>{style['icon']} {tier}</span>"
    )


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
    # own risk tier) rather than recomputing it -- assign_tier in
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


def api_get(path: str, **kwargs):
    """GET the backend; raises requests.exceptions.RequestException on failure."""
    resp = requests.get(f"{API_URL}{path}", timeout=kwargs.pop("timeout", 30), **kwargs)
    resp.raise_for_status()
    return resp.json()


def api_post(path: str, json_body: dict, timeout: int = 60):
    headers = {"X-API-Key": API_KEY} if API_KEY else {}
    resp = requests.post(f"{API_URL}{path}", json=json_body, headers=headers, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def api_error_banner(exc: Exception) -> None:
    st.error(f"Could not reach the credit memo API at {API_URL}.\n\n{exc}")


def human_in_the_loop_footer() -> None:
    st.markdown(
        '<div class="app-footer">This is a decision-support tool. It never '
        "approves, denies, or auto-adopts a policy change — a human "
        "underwriter or risk officer always makes the final call.</div>",
        unsafe_allow_html=True,
    )


def inject_css() -> None:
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

        .tier-chip {
            display: inline-flex; align-items: center; gap: 4px;
            padding: 3px 10px; border-radius: 999px;
            font-weight: 700; font-size: 0.78rem;
            border: 1.2px solid currentColor;
            white-space: nowrap;
        }

        .policy-chip {
            display: inline-block; padding: 5px 13px; margin: 3px 6px 3px 0;
            border-radius: 999px; font-size: 0.8rem; font-weight: 600;
            background: rgba(124, 58, 237, 0.12); color: #9061f9;
            border: 1px solid rgba(124, 58, 237, 0.35);
        }

        .doc-chip {
            display: inline-block; padding: 5px 13px; margin: 3px 6px 3px 0;
            border-radius: 999px; font-size: 0.8rem; font-weight: 600;
            background: rgba(12, 163, 12, 0.12); color: #0ca30c;
            border: 1px solid rgba(12, 163, 12, 0.35);
        }

        .empty-state { text-align: center; padding: 3.2rem 1rem; opacity: 0.55; }
        .empty-state .big { font-size: 2.2rem; margin-bottom: 0.6rem; }

        .duration-note { opacity: 0.55; font-size: 0.8rem; margin-top: 0.4rem; }

        .kpi-card {
            border: 1px solid var(--border-hairline);
            border-radius: 14px;
            padding: 1.1rem 1.3rem;
            height: 100%;
        }
        .kpi-label {
            font-size: 0.72rem; font-weight: 700; text-transform: uppercase;
            letter-spacing: 0.06em; color: var(--text-secondary); margin-bottom: 0.3rem;
        }
        .kpi-value { font-size: 1.6rem; font-weight: 800; letter-spacing: -0.01em; }
        .kpi-sub { font-size: 0.78rem; color: var(--text-muted); margin-top: 0.2rem; }

        .app-footer {
            margin-top: 2.4rem; padding-top: 1rem;
            border-top: 1px solid var(--border-hairline);
            font-size: 0.78rem; color: var(--text-muted); text-align: center;
        }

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


def render_hero(eyebrow: str, title: str, description: str) -> None:
    st.markdown(
        f"""
        <div class="hero">
          <div class="eyebrow">{eyebrow}</div>
          <h1>{title}</h1>
          <p>{description}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
