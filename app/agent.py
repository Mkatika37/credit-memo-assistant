from langgraph.graph import StateGraph, START, END
from typing import TypedDict, Optional, List, Dict, Any
from app.models import LoanApplication
from app.nodes import (
    ingest, compute_metrics_node, retrieve_policy_node,
    assess_risk_node, draft_memo_node, review_gate_node,
    triage_node, investigate_node, gather_evidence_node
)
from app.observability import instrument_node

class GraphState(TypedDict):
    application: LoanApplication
    metrics: Optional[dict]
    policy: List[str]
    # Phase 14 Part 7: which exact chunk (id + SHA-256 content hash)
    # grounded this memo's cited policies -- see app/rag.py::retrieve_policy.
    policy_provenance: List[Dict[str, Any]]
    risk_score: Optional[float]
    risk_tier: Optional[str]
    needs_review: bool
    memo: Optional[str]
    audit: Dict[str, Any]

    # Phase 6.5 additions
    needs_investigation: bool
    missing_fields: List[str]
    investigation_notes: List[str]
    loop_count: int

    # Phase 10.3 additions
    needs_evidence: bool
    evidence_reasons: List[str]
    evidence_gathered: List[str]
    discrepancies: List[Dict[str, Any]]
    evidence_confidence: float

    # Phase 13 Part C additions -- populated by app.observability.instrument_node
    # (stage_timings) and by draft_memo_node/investigate_node/gather_evidence_node
    # (llm_usage), each node reading the current list and appending its own entry.
    stage_timings: Dict[str, List[float]]
    llm_usage: List[Dict[str, Any]]

def route_triage(state: GraphState):
    if state.get("needs_investigation") and state.get("loop_count", 0) < 2:
        return "investigate"
    if state.get("needs_evidence"):
        return "gather_evidence"
    return "draft_memo"

workflow = StateGraph(GraphState)

workflow.add_node("ingest", instrument_node("ingest")(ingest))
workflow.add_node("compute_metrics", instrument_node("compute_metrics")(compute_metrics_node))
workflow.add_node("retrieve_policy", instrument_node("retrieve_policy")(retrieve_policy_node))
workflow.add_node("assess_risk", instrument_node("assess_risk")(assess_risk_node))
workflow.add_node("triage", instrument_node("triage")(triage_node))
workflow.add_node("investigate", instrument_node("investigate")(investigate_node))
workflow.add_node("gather_evidence", instrument_node("gather_evidence")(gather_evidence_node))
workflow.add_node("draft_memo", instrument_node("draft_memo")(draft_memo_node))
workflow.add_node("review_gate", instrument_node("review_gate")(review_gate_node))

workflow.add_edge(START, "ingest")
workflow.add_edge("ingest", "compute_metrics")
workflow.add_edge("compute_metrics", "retrieve_policy")
workflow.add_edge("retrieve_policy", "assess_risk")
workflow.add_edge("assess_risk", "triage")

# Triage conditional edge
workflow.add_conditional_edges(
    "triage",
    route_triage,
    {
        "investigate": "investigate",
        "gather_evidence": "gather_evidence",
        "draft_memo": "draft_memo"
    }
)

# Bounded re-assessment loop: investigate feeds back into compute_metrics so
# the case is re-triaged with fresh context. route_triage (with its loop_count
# cap) decides whether to investigate again or move on to draft_memo.
workflow.add_edge("investigate", "compute_metrics")
# gather_evidence is a one-shot terminal branch (Phase 10.3): it does not loop
# back through triage -- it enriches the case once, then always drafts.
workflow.add_edge("gather_evidence", "draft_memo")
workflow.add_edge("draft_memo", "review_gate")
workflow.add_edge("review_gate", END)

app_graph = workflow.compile()
