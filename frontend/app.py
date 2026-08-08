"""
AI Credit Memo Assistant — Streamlit console (Phase 12).

This UI contains NO credit logic. Every page here only calls the FastAPI
backend and renders the response. All LTV/DTI math, risk scoring, RAG
retrieval, evidence gathering, policy re-scoring, and LLM drafting happen
server-side (app/*.py).

Run with the backend already running:
    uvicorn app.main:app --reload
    streamlit run frontend/app.py
"""

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import API_URL, human_in_the_loop_footer, inject_css
from pages_about import render as render_about
from pages_new_assessment import render as render_new_assessment
from pages_policy_impact import render as render_policy_impact
from pages_portfolio import render as render_portfolio

st.set_page_config(page_title="AI Credit Memo Assistant", page_icon="🏦", layout="wide")
inject_css()

with st.sidebar:
    st.markdown("## 🏦 Credit Memo Assistant")
    st.caption("Agentic underwriting decision-support console")
    st.markdown("---")

pages = [
    st.Page(render_new_assessment, title="New Assessment", icon="🧾", url_path="new-assessment", default=True),
    st.Page(render_portfolio, title="Portfolio", icon="📊", url_path="portfolio"),
    st.Page(render_policy_impact, title="Policy Impact", icon="⚖️", url_path="policy-impact"),
    st.Page(render_about, title="About", icon="ℹ️", url_path="about"),
]
nav = st.navigation(pages, position="sidebar")

with st.sidebar:
    st.markdown("---")
    st.markdown(
        "- **UI → API → Agent** — this app has no credit logic of its own\n"
        "- LTV, DTI, and the risk tier are computed in plain Python\n"
        "- The LLM only drafts prose from facts already computed\n"
        "- HIGH / CRITICAL tiers are always flagged for human review\n"
        "- Policy Impact **simulates** — it never changes a stored loan"
    )
    st.markdown("---")
    st.caption(f"API endpoint: `{API_URL}`")
    st.caption("Audit trail: `GET /memos`")

nav.run()
human_in_the_loop_footer()
