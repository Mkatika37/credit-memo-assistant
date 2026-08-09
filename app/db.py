"""
Persistence for the credit-memo audit trail (LEND-007: every drafted
memo must record the computed metrics, the policies applied, the risk tier,
and whether the case was escalated, so it can be reconstructed later).

This module only stores what the graph already computed — it does not
compute or alter anything itself.

Backend: SQLite by default (DB_PATH). If DATABASE_URL is set (a Postgres
connection string -- RDS, in the Phase 9 AWS deployment), that takes over
instead: same schema, same public functions, a different driver and SQL
dialect underneath. Local dev, Docker, and the test suite never set
DATABASE_URL, so their behavior is byte-for-byte unchanged.
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

DB_PATH = os.getenv("DB_PATH", "./data/credit_memo.db")
DATABASE_URL = os.getenv("DATABASE_URL", "")
_IS_POSTGRES = DATABASE_URL.startswith("postgres")

# REAL/TEXT/INTEGER are valid column types in both SQLite and Postgres, so
# these three schemas need no per-backend variant.
SCHEMA = """
CREATE TABLE IF NOT EXISTS memos (
    request_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    loan_amount REAL,
    property_value REAL,
    income REAL,
    interest_rate REAL,
    loan_term REAL,
    debt_to_income REAL,
    ltv REAL,
    dti REAL,
    risk_score REAL,
    risk_tier TEXT,
    needs_review INTEGER,
    needs_investigation_triggered INTEGER,
    loop_count INTEGER,
    memo TEXT,
    policies TEXT,
    investigation_notes TEXT,
    evidence_gathered TEXT,
    discrepancies TEXT,
    evidence_confidence REAL,
    duration_ms REAL
)
"""

# Phase 11.1 (PHASE11_POLICY_IMPACT.md, Part A): the "current book" -- scored
# HMDA applications persisted so a policy change can later be re-run against
# them. Deterministic figures only (ltv/dti/risk_score/tier come straight out
# of app/metrics.py); nothing here is LLM-generated.
PORTFOLIO_SCHEMA = """
CREATE TABLE IF NOT EXISTS portfolio (
    application_id TEXT PRIMARY KEY,
    ltv REAL,
    dti REAL,
    risk_score REAL,
    tier TEXT,
    current_status TEXT,
    loan_amount REAL,
    interest_rate REAL
)
"""

# Phase 13 Part C (observability): one row per API request. stage_ms is a
# JSON dict of {node_name: [duration_ms, ...]} -- a list because loop nodes
# (compute_metrics, triage, investigate) can run more than once per
# request. GET /metrics aggregates across recent rows for p50/p95.
REQUEST_METRICS_SCHEMA = """
CREATE TABLE IF NOT EXISTS request_metrics (
    request_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    endpoint TEXT,
    total_ms REAL,
    stage_ms TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    total_tokens INTEGER,
    estimated_cost_usd REAL,
    llm_calls INTEGER
)
"""

_MEMO_COLUMNS = [
    "request_id", "created_at", "loan_amount", "property_value", "income",
    "interest_rate", "loan_term", "debt_to_income", "ltv", "dti",
    "risk_score", "risk_tier", "needs_review", "needs_investigation_triggered",
    "loop_count", "memo", "policies", "investigation_notes",
    "evidence_gathered", "discrepancies", "evidence_confidence", "duration_ms",
    "policy_provenance",
]

_PORTFOLIO_COLUMNS = [
    "application_id", "ltv", "dti", "risk_score", "tier", "current_status",
    "loan_amount", "interest_rate",
]

_REQUEST_METRICS_COLUMNS = [
    "request_id", "created_at", "endpoint", "total_ms", "stage_ms",
    "prompt_tokens", "completion_tokens", "total_tokens",
    "estimated_cost_usd", "llm_calls",
]


@contextmanager
def _connect():
    if _IS_POSTGRES:
        import psycopg2
        import psycopg2.extras

        conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()
    else:
        os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def _placeholder() -> str:
    return "%s" if _IS_POSTGRES else "?"


def _upsert_sql(table: str, pk: str, columns: List[str]) -> str:
    """
    SQLite has no ON CONFLICT-based upsert story as simple as INSERT OR
    REPLACE; Postgres has no INSERT OR REPLACE. Building both from one
    column list keeps a 22-column table (memos) from needing two
    hand-maintained copies that could silently drift apart.
    """
    col_list = ", ".join(columns)
    if _IS_POSTGRES:
        values = ", ".join(f"%({c})s" for c in columns)
        updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c != pk)
        return (
            f"INSERT INTO {table} ({col_list}) VALUES ({values}) "
            f"ON CONFLICT ({pk}) DO UPDATE SET {updates}"
        )
    values = ", ".join(f":{c}" for c in columns)
    return f"INSERT OR REPLACE INTO {table} ({col_list}) VALUES ({values})"


def _existing_columns(cur, table: str) -> set:
    if _IS_POSTGRES:
        cur.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s",
            (table,),
        )
        return {row["column_name"] for row in cur.fetchall()}
    cur.execute(f"PRAGMA table_info({table})")
    return {row["name"] for row in cur.fetchall()}


_NEW_COLUMNS = [
    ("evidence_gathered", "TEXT"),
    ("discrepancies", "TEXT"),
    ("evidence_confidence", "REAL"),
    # Phase 14 Part 7 (chunk hashing): which exact chunk version (id +
    # SHA-256 content hash) grounded this memo's cited policies -- JSON
    # list of {"id": ..., "chunk_hash": ...}.
    ("policy_provenance", "TEXT"),
]

# Phase 11 Part B needs loan_amount (dollar exposure) and interest_rate
# (required input to compute_risk_score) alongside the columns Phase 11.1
# already shipped with.
_NEW_PORTFOLIO_COLUMNS = [
    ("loan_amount", "REAL"),
    ("interest_rate", "REAL"),
]


def init_db() -> None:
    with _connect() as conn:
        cur = conn.cursor()
        cur.execute(SCHEMA)
        cur.execute(PORTFOLIO_SCHEMA)
        cur.execute(REQUEST_METRICS_SCHEMA)

        # Migrate DBs created before Phase 10.3 added these columns.
        existing = _existing_columns(cur, "memos")
        for name, coltype in _NEW_COLUMNS:
            if name not in existing:
                cur.execute(f"ALTER TABLE memos ADD COLUMN {name} {coltype}")

        # Migrate portfolio DBs created before Phase 11 Part B added these.
        existing_portfolio = _existing_columns(cur, "portfolio")
        for name, coltype in _NEW_PORTFOLIO_COLUMNS:
            if name not in existing_portfolio:
                cur.execute(f"ALTER TABLE portfolio ADD COLUMN {name} {coltype}")


def save_memo(record: Dict[str, Any]) -> None:
    with _connect() as conn:
        cur = conn.cursor()
        cur.execute(_upsert_sql("memos", "request_id", _MEMO_COLUMNS), record)


def get_memo(request_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        cur = conn.cursor()
        cur.execute(
            f"SELECT * FROM memos WHERE request_id = {_placeholder()}", (request_id,)
        )
        row = cur.fetchone()
        return _row_to_dict(row) if row else None


def list_memos(limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    with _connect() as conn:
        cur = conn.cursor()
        ph = _placeholder()
        cur.execute(
            f"SELECT * FROM memos ORDER BY created_at DESC LIMIT {ph} OFFSET {ph}",
            (limit, offset),
        )
        rows = cur.fetchall()
        return [_row_to_dict(r) for r in rows]


def _row_to_dict(row: Any) -> Dict[str, Any]:
    d = dict(row)
    d["needs_review"] = bool(d["needs_review"])
    d["needs_investigation_triggered"] = bool(d["needs_investigation_triggered"])
    d["policies"] = json.loads(d["policies"]) if d["policies"] else []
    d["investigation_notes"] = (
        json.loads(d["investigation_notes"]) if d["investigation_notes"] else []
    )
    d["evidence_gathered"] = (
        json.loads(d["evidence_gathered"]) if d.get("evidence_gathered") else []
    )
    d["policy_provenance"] = (
        json.loads(d["policy_provenance"]) if d.get("policy_provenance") else []
    )
    d["discrepancies"] = (
        json.loads(d["discrepancies"]) if d.get("discrepancies") else []
    )
    return d


def save_portfolio_entries(entries: List[Dict[str, Any]]) -> None:
    """Bulk upsert scored loans into the portfolio (Phase 11.1)."""
    with _connect() as conn:
        cur = conn.cursor()
        cur.executemany(_upsert_sql("portfolio", "application_id", _PORTFOLIO_COLUMNS), entries)


def get_portfolio() -> List[Dict[str, Any]]:
    with _connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM portfolio ORDER BY application_id")
        rows = cur.fetchall()
        return [dict(r) for r in rows]


def save_request_metrics(record: Dict[str, Any]) -> None:
    """Phase 13 Part C: one row of timing/token/cost data per API request."""
    with _connect() as conn:
        cur = conn.cursor()
        cur.execute(_upsert_sql("request_metrics", "request_id", _REQUEST_METRICS_COLUMNS), record)


def list_request_metrics(limit: int = 200) -> List[Dict[str, Any]]:
    with _connect() as conn:
        cur = conn.cursor()
        cur.execute(
            f"SELECT * FROM request_metrics ORDER BY created_at DESC LIMIT {_placeholder()}",
            (limit,),
        )
        rows = cur.fetchall()
        return [dict(r) for r in rows]
