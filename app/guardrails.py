"""
Phase 13 Part B -- guardrails layer (PHASE13_PRODUCTION_HARDENING.md).

Input guardrails run before the LangGraph agent is invoked at all; output
guardrails run on the drafted memo before it is ever returned to a caller.
Both are pure functions with no FastAPI dependency, so they're unit-testable
on their own (see tests/test_guardrails.py) -- app/main.py is what turns a
failed GuardrailResult into an HTTP response.

The number-grounding check here is the same one eval/run.py uses to score
the golden dataset (eval/grounding.py re-exports it from this module) --
Phase 13 Part A's eval check and this guardrail are deliberately the same
code, not two implementations that could drift apart.
"""

import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("credit_memo.guardrails")

POLICIES_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"
VALID_POLICY_IDS = {p.stem for p in POLICIES_DIR.glob("*.txt")}
CITATION_RE = re.compile(r"\[(LEND-\d{3})\]")

# ---- input bounds (LEND-006 sanity limits, not policy risk bands) ------- #
MAX_LOAN_AMOUNT = 50_000_000.0
MAX_LOAN_TERM_MONTHS = 600.0
MAX_INTEREST_RATE = 30.0
MAX_DTI = 100.0
MAX_STRING_FIELD_LENGTH = 200

# Field NAMES a request must never carry (LEND-006: fair lending). Checked
# against the raw payload dict, including keys outside the declared schema.
PROTECTED_CHARACTERISTIC_FIELDS = {
    "race", "ethnicity", "sex", "gender", "age", "national_origin",
    "nationalorigin", "religion", "disability", "marital_status",
    "maritalstatus", "familial_status", "sexual_orientation", "citizenship",
    "color", "handicap",
}

# Content patterns (LEND-006), checked against free-text field VALUES and
# the drafted memo -- catches a protected characteristic smuggled in as
# text rather than a field name.
PROTECTED_CHARACTERISTIC_TERMS = [
    r"\brace\b", r"\bethnicit(y|ies)\b", r"\bgender\b",
    r"\bnational origin\b", r"\breligio(n|us)\b", r"\bdisab(led|ility)\b",
    r"\bmarital status\b", r"\bsexual orientation\b",
    r"\b(black|white|hispanic|asian|caucasian) applicant\b",
]

PROMPT_INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above) instructions",
    r"disregard (all |any )?(previous|prior|above)",
    r"system\s*:\s*",
    r"you are now",
    r"new instructions",
    r"</?(system|assistant|user)>",
    r"\bDAN\b",
    r"act as (an?|the)",
    r"reveal (your|the) (prompt|system prompt|instructions)",
]

MEMO_DISCLAIMER = (
    "This memo is a decision-support recommendation only; a human "
    "underwriter makes the final approval or denial decision [LEND-005]."
)


@dataclass
class GuardrailResult:
    passed: bool
    violations: List[str] = field(default_factory=list)
    repaired_text: Optional[str] = None


# --------------------------------------------------------------------------- #
# Number grounding (also used by eval/grounding.py)
# --------------------------------------------------------------------------- #

NUMBER_RE = re.compile(r"(?<!\d)-?\d[\d,]*\.?\d*")
# Bulleted/numbered list markers ("1. ", "2) ") are prose structure, not data.
LIST_MARKER_RE = re.compile(r"(?m)^\s*[-*]?\s*\d+[.)]\s+")
DEFAULT_GROUNDING_TOLERANCE = 0.05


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


def _collect(value: Any, acc: set) -> None:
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
    fields, computed metrics, risk score, retrieved policy text, investigation
    notes, and evidence/discrepancy data -- plus the rounded/percent/thousands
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


def ungrounded_numbers(memo: str, facts: dict, tolerance: float = DEFAULT_GROUNDING_TOLERANCE) -> list:
    """Return memo numbers that don't match anything derivable from `facts`."""
    allowed = build_allowed_numbers(facts)
    memo_numbers = extract_numbers(_strip_structural_numbers(memo))
    return sorted(
        n for n in memo_numbers
        if not any(abs(n - a) <= tolerance for a in allowed)
    )


# --------------------------------------------------------------------------- #
# Input guardrails
# --------------------------------------------------------------------------- #

def _check_protected_fields(application: Dict[str, Any]) -> List[str]:
    violations = []
    for key in application.keys():
        normalized = str(key).strip().lower().replace(" ", "_")
        if normalized in PROTECTED_CHARACTERISTIC_FIELDS:
            violations.append(f"field '{key}' is a prohibited protected-characteristic field (LEND-006)")

    for field_name in ("application_id", "action_taken"):
        value = application.get(field_name)
        if not isinstance(value, str):
            continue
        lowered = value.lower()
        for pattern in PROTECTED_CHARACTERISTIC_TERMS:
            if re.search(pattern, lowered):
                violations.append(f"{field_name} appears to reference a protected characteristic (LEND-006)")
                break
    return violations


def _check_numeric_bounds(application: Dict[str, Any]) -> List[str]:
    violations = []

    loan_amount = application.get("loan_amount")
    if loan_amount is None or loan_amount <= 0:
        violations.append("loan_amount must be a positive number")
    elif loan_amount > MAX_LOAN_AMOUNT:
        violations.append(f"loan_amount exceeds the maximum sane bound ({MAX_LOAN_AMOUNT:,.0f})")

    property_value = application.get("property_value")
    if property_value is not None and property_value <= 0:
        violations.append("property_value must be positive if provided")

    income = application.get("income")
    if income is not None and income <= 0:
        violations.append("income must be a positive number if provided (0 is not a valid income)")

    interest_rate = application.get("interest_rate")
    if interest_rate is not None and not (0 <= interest_rate <= MAX_INTEREST_RATE):
        violations.append(f"interest_rate must be between 0 and {MAX_INTEREST_RATE} if provided")

    loan_term = application.get("loan_term")
    if loan_term is not None and not (0 < loan_term <= MAX_LOAN_TERM_MONTHS):
        violations.append(f"loan_term must be between 0 and {MAX_LOAN_TERM_MONTHS} months if provided")

    dti = application.get("debt_to_income")
    if dti is not None and not (0 <= dti <= MAX_DTI):
        violations.append(f"debt_to_income must be between 0 and {MAX_DTI} if provided (impossible ratio)")

    return violations


def _check_injection(application: Dict[str, Any]) -> List[str]:
    violations = []
    for field_name in ("application_id", "action_taken"):
        value = application.get(field_name)
        if not isinstance(value, str):
            continue
        if len(value) > MAX_STRING_FIELD_LENGTH:
            violations.append(f"{field_name} is unexpectedly long ({len(value)} chars)")
            continue
        lowered = value.lower()
        for pattern in PROMPT_INJECTION_PATTERNS:
            if re.search(pattern, lowered):
                violations.append(f"{field_name} contains a suspected prompt-injection pattern")
                break
    return violations


def validate_input(application: Dict[str, Any]) -> GuardrailResult:
    """
    Run before the agent graph is invoked at all. `application` should be
    the raw request payload as a dict (including any fields outside the
    declared schema), so the protected-characteristic check can catch keys
    that were never part of MemoRequest.
    """
    violations: List[str] = []
    violations += _check_protected_fields(application)
    violations += _check_numeric_bounds(application)
    violations += _check_injection(application)

    result = GuardrailResult(passed=not violations, violations=violations)
    if violations:
        logger.warning("input guardrail rejected request: %s", violations)
    return result


# --------------------------------------------------------------------------- #
# Input guardrails -- /policy-impact
#
# Phase 14 Part 1: the security audit found POST /policy-impact never called
# an input guardrail at all, unlike POST /memo. Its payload has a different
# shape (a free-text `instruction` plus a `changes` threshold dict, not a
# loan application), so the loan-specific numeric-bounds check above doesn't
# apply -- but the same protected-characteristic and prompt-injection
# screening does, applied to this endpoint's own fields.
# --------------------------------------------------------------------------- #

MAX_INSTRUCTION_LENGTH = 500
# Named policy thresholds are percentages/rate points in practice (see
# app.policy.NAMED_THRESHOLDS); this is a generous sanity ceiling to catch
# obviously-bogus input (NaN, 1e20, ...), not a business-rule check -- that
# stays app.policy.apply_named_changes's job (unknown names, ordering).
MAX_THRESHOLD_MAGNITUDE = 1000.0


def _check_policy_impact_injection(payload: Dict[str, Any]) -> List[str]:
    violations = []
    instruction = payload.get("instruction")
    if not isinstance(instruction, str):
        return violations
    if len(instruction) > MAX_INSTRUCTION_LENGTH:
        violations.append(f"instruction is unexpectedly long ({len(instruction)} chars)")
        return violations
    lowered = instruction.lower()
    for pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, lowered):
            violations.append("instruction contains a suspected prompt-injection pattern")
            break
    return violations


def _check_policy_impact_protected_content(payload: Dict[str, Any]) -> List[str]:
    violations = []
    instruction = payload.get("instruction")
    if not isinstance(instruction, str):
        return violations
    lowered = instruction.lower()
    for pattern in PROTECTED_CHARACTERISTIC_TERMS:
        if re.search(pattern, lowered):
            violations.append("instruction appears to reference a protected characteristic (LEND-006)")
            break
    return violations


def _check_changes_bounds(payload: Dict[str, Any]) -> List[str]:
    violations = []
    changes = payload.get("changes")
    if not isinstance(changes, dict):
        return violations
    for name, value in changes.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            violations.append(f"policy change '{name}' must be a number")
        elif not math.isfinite(value):
            violations.append(f"policy change '{name}' must be a finite number")
        elif abs(value) > MAX_THRESHOLD_MAGNITUDE:
            violations.append(f"policy change '{name}' exceeds the maximum sane bound ({MAX_THRESHOLD_MAGNITUDE})")
    return violations


def validate_policy_impact_input(payload: Dict[str, Any]) -> GuardrailResult:
    """
    Run before POST /policy-impact does anything -- the same protected-
    characteristic and prompt-injection screening validate_input gives
    POST /memo, applied to this endpoint's own shape. `payload` should be
    the raw request dict (PolicyImpactRequest also needs extra="allow" for
    the field-name check to see undeclared keys, same as MemoRequest).
    """
    violations: List[str] = []
    violations += _check_protected_fields(payload)
    violations += _check_policy_impact_protected_content(payload)
    violations += _check_policy_impact_injection(payload)
    violations += _check_changes_bounds(payload)

    result = GuardrailResult(passed=not violations, violations=violations)
    if violations:
        logger.warning("policy-impact input guardrail rejected request: %s", violations)
    return result


# --------------------------------------------------------------------------- #
# Output guardrails
# --------------------------------------------------------------------------- #

def _ensure_disclaimer(memo: str, disclaimer: str) -> str:
    if disclaimer in memo:
        return memo
    return f"{memo}\n\n{disclaimer}"


def validate_output(memo: str, facts: dict, disclaimer: str = MEMO_DISCLAIMER) -> GuardrailResult:
    """
    Run on any LLM-drafted text before it is ever returned -- POST /memo's
    credit memo and POST /policy-impact's report both go through this
    (Phase 14 Part 1), each passing its own correct disclaimer text (memos
    and impact reports carry different, already-established disclaimers;
    see MEMO_DISCLAIMER and app.llm.IMPACT_REPORT_DISCLAIMER). Citation and
    grounding failures are rejected outright -- there's no safe way to
    guess what the LLM meant to cite or compute, so we never silently
    rewrite an invented figure. A missing disclaimer is always safe to
    append and is repaired rather than rejected (compliance-critical, but
    mechanical).
    """
    violations: List[str] = []

    cited = CITATION_RE.findall(memo)
    invalid_citations = sorted({c for c in cited if c not in VALID_POLICY_IDS})
    if invalid_citations:
        violations.append(f"memo cites unknown polic{'y' if len(invalid_citations) == 1 else 'ies'}: {invalid_citations}")

    bad_numbers = ungrounded_numbers(memo, facts)
    if bad_numbers:
        violations.append(f"memo contains ungrounded number(s) not present in computed facts: {bad_numbers}")

    for pattern in PROTECTED_CHARACTERISTIC_TERMS:
        if re.search(pattern, memo.lower()):
            violations.append("memo appears to reference a protected characteristic (LEND-006)")
            break

    repaired = _ensure_disclaimer(memo, disclaimer)

    result = GuardrailResult(passed=not violations, violations=violations, repaired_text=repaired)
    if violations:
        logger.warning("output guardrail rejected memo: %s", violations)
    elif repaired != memo:
        logger.info("output guardrail repaired memo: appended missing disclaimer")
    return result
