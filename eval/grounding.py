"""
Grounding check: every number the LLM writes in a memo must trace back to a
number already present in the `facts` dict it was given (app/nodes.py's
draft_memo_node builds that dict; app/llm.py's SYSTEM_PROMPT rule #3 tells
the model never to invent, estimate, or change a number). This module finds
memo numbers that don't trace back to anything -- the signature of a
hallucinated figure.
"""

import re

CITATION_RE = re.compile(r"\[LEND-\d{3}\]")
# (?<!\d) keeps a hyphenated range like "6-8%" or "80-95%" (straight from
# policy text) from being misread as a negative number "-8" / "-95" -- the
# leading '-' only counts as a sign when it isn't glued to a preceding digit.
NUMBER_RE = re.compile(r"(?<!\d)-?\d[\d,]*\.?\d*")
# Bulleted/numbered list markers ("1. ", "2) ") are prose structure, not data.
LIST_MARKER_RE = re.compile(r"(?m)^\s*[-*]?\s*\d+[.)]\s+")

DEFAULT_TOLERANCE = 0.05


def _strip_structural_numbers(memo: str) -> str:
    text = CITATION_RE.sub(" ", memo)
    text = LIST_MARKER_RE.sub(" ", text)
    return text


def extract_numbers(text: str) -> set:
    numbers = set()
    for match in NUMBER_RE.finditer(text):
        raw = match.group().replace(",", "")
        try:
            numbers.add(float(raw))
        except ValueError:
            continue
    return numbers


def _collect(value, acc: set) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        acc.add(float(value))
    elif isinstance(value, str):
        acc |= extract_numbers(value)
    elif isinstance(value, dict):
        for v in value.values():
            _collect(v, acc)
    elif isinstance(value, list):
        for v in value:
            _collect(v, acc)


def build_allowed_numbers(facts: dict) -> set:
    """
    Every number that legitimately traces back to `facts` -- application
    fields, computed metrics, risk score, retrieved policy text (including
    the numeric thresholds/weights named there), investigation notes, and
    evidence/discrepancy data -- plus the rounded/percent/thousands
    variants an LLM commonly uses when writing prose about the same figure
    (e.g. risk_score=0.8 -> "80%"; loan_amount=340000 -> "$340K").
    """
    raw: set = set()
    _collect(facts, raw)

    allowed = set(raw)
    for n in raw:
        allowed.add(round(n))
        allowed.add(round(n, 1))
        allowed.add(round(n, 2))
        if 0 <= n <= 1:
            allowed.add(round(n * 100))
            allowed.add(round(n * 100, 1))
        if abs(n) >= 1000:
            allowed.add(round(n / 1000, 1))
            allowed.add(round(n / 1000))
    return allowed


def ungrounded_numbers(memo: str, facts: dict, tolerance: float = DEFAULT_TOLERANCE) -> list:
    """Return memo numbers that don't match anything derivable from `facts`."""
    allowed = build_allowed_numbers(facts)
    memo_numbers = extract_numbers(_strip_structural_numbers(memo))
    return sorted(
        n for n in memo_numbers
        if not any(abs(n - a) <= tolerance for a in allowed)
    )
