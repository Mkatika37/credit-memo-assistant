"""
SQLite persistence for the credit-memo audit trail (LEND-007: every drafted
memo must record the computed metrics, the policies applied, the risk tier,
and whether the case was escalated, so it can be reconstructed later).

This module only stores what the graph already computed — it does not
compute or alter anything itself.
"""

import json
import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

DB_PATH = os.getenv("DB_PATH", "./data/credit_memo.db")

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
    duration_ms REAL
)
"""


@contextmanager
def _connect():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _connect() as conn:
        conn.execute(SCHEMA)


def save_memo(record: Dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO memos (
                request_id, created_at, loan_amount, property_value, income,
                interest_rate, loan_term, debt_to_income, ltv, dti,
                risk_score, risk_tier, needs_review, needs_investigation_triggered,
                loop_count, memo, policies, investigation_notes, duration_ms
            ) VALUES (
                :request_id, :created_at, :loan_amount, :property_value, :income,
                :interest_rate, :loan_term, :debt_to_income, :ltv, :dti,
                :risk_score, :risk_tier, :needs_review, :needs_investigation_triggered,
                :loop_count, :memo, :policies, :investigation_notes, :duration_ms
            )
            """,
            record,
        )


def get_memo(request_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM memos WHERE request_id = ?", (request_id,)
        ).fetchone()
        return _row_to_dict(row) if row else None


def list_memos(limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM memos ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [_row_to_dict(r) for r in rows]


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d["needs_review"] = bool(d["needs_review"])
    d["needs_investigation_triggered"] = bool(d["needs_investigation_triggered"])
    d["policies"] = json.loads(d["policies"]) if d["policies"] else []
    d["investigation_notes"] = (
        json.loads(d["investigation_notes"]) if d["investigation_notes"] else []
    )
    return d
