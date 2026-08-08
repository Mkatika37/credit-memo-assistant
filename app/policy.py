"""
Phase 11 Part B (PHASE11_POLICY_IMPACT.md) — the set of policy thresholds
that can be changed, and how a change is represented.

Deliberately bounded: only the numbers POLICY.md actually names (LEND-001
through LEND-004) can move, and only within a fixed, whitelisted set of
named knobs. A "policy change" is a dict of {named_threshold: new_value};
apply_named_changes validates it and returns a full, still-deterministic
policy (never anything the LLM invented on its own).
"""

import copy
from typing import Dict

from app.metrics import DTI_BOUNDARIES, LTV_BOUNDARIES, RATE_BOUNDARIES, TIER_BOUNDARIES

DEFAULT_POLICY = {
    "ltv_boundaries": list(LTV_BOUNDARIES),
    "dti_boundaries": list(DTI_BOUNDARIES),
    "rate_boundaries": list(RATE_BOUNDARIES),
    "tier_boundaries": list(TIER_BOUNDARIES),
}

# name -> (policy dict key, index into that boundary list). Each name is
# tied to a specific number POLICY.md calls out by ID.
NAMED_THRESHOLDS = {
    "ltv_conforming_max": ("ltv_boundaries", 0),        # LEND-001: <=80% no PMI required
    "ltv_pmi_ceiling": ("ltv_boundaries", 1),            # LEND-001: 80-90% PMI weight-band edge
    "ltv_high_risk_threshold": ("ltv_boundaries", 2),    # LEND-001: >95% high-risk, senior underwriter
    "dti_weighting_floor": ("dti_boundaries", 0),        # LEND-002: <36% low-risk weight-band edge
    "dti_qm_limit": ("dti_boundaries", 1),               # LEND-002: 43% qualified-mortgage limit
    "dti_high_risk_threshold": ("dti_boundaries", 2),    # LEND-002: >50% high-risk
    "rate_low_risk_ceiling": ("rate_boundaries", 0),     # LEND-003: <4% weight-band edge
    "rate_moderate_ceiling": ("rate_boundaries", 1),     # LEND-003: 4-6% weight-band edge
    "rate_high_risk_threshold": ("rate_boundaries", 2),  # LEND-003: >8% high-risk
    "tier_low_medium_boundary": ("tier_boundaries", 0),  # LEND-004: LOW/MEDIUM split
    "tier_medium_high_boundary": ("tier_boundaries", 1), # LEND-004: MEDIUM/HIGH split
    "tier_high_critical_boundary": ("tier_boundaries", 2),  # LEND-004: HIGH/CRITICAL split
}


def apply_named_changes(changes: Dict[str, float]) -> dict:
    """
    Return a full policy dict (DEFAULT_POLICY with the requested thresholds
    overridden). Raises ValueError on any unknown name or on a change that
    would make a boundary list stop increasing -- a "policy" that crosses
    its own bands isn't meaningful and shouldn't silently be re-scored.
    """
    unknown = [name for name in changes if name not in NAMED_THRESHOLDS]
    if unknown:
        raise ValueError(
            f"Unknown policy threshold(s): {unknown}. "
            f"Allowed: {sorted(NAMED_THRESHOLDS)}"
        )

    policy = copy.deepcopy(DEFAULT_POLICY)
    for name, value in changes.items():
        array_key, idx = NAMED_THRESHOLDS[name]
        policy[array_key][idx] = float(value)

    for array_key in ("ltv_boundaries", "dti_boundaries", "rate_boundaries", "tier_boundaries"):
        boundaries = policy[array_key]
        if boundaries != sorted(boundaries):
            raise ValueError(
                f"{array_key} must stay increasing after the change: {boundaries}"
            )

    return policy
