# POLICY.md — Lending policies (the RAG corpus)

> **Agent: split these into individual policy documents under `data/policies/`
> (one file per policy, or one file with clear IDs) and embed them into ChromaDB
> for retrieval. Each policy has an ID the memo must cite when it applies.**

These are illustrative firm lending policies. They ground the credit memo and
define the deterministic thresholds. Every credit assessment must cite the
policy IDs it relied on.

---

**LEND-001 — Loan-to-Value (LTV) limits**
Standard conforming loans require LTV at or below 80%. LTV between 80% and 95%
requires private mortgage insurance (PMI). LTV above 95% is high-risk and
requires senior underwriter approval. LTV weighting in the risk score:
<80% = 0.2, 80–90% = 0.5, 90–95% = 0.8, >95% = 1.0.

**LEND-002 — Debt-to-Income (DTI) limits**
Total DTI should not exceed 43% for a qualified mortgage. DTI between 43% and 50%
is elevated risk and requires compensating factors. DTI above 50% is high-risk.
DTI weighting: <36% = 0.2, 36–43% = 0.5, 43–50% = 0.8, >50% = 1.0.

**LEND-003 — Interest-rate risk band**
Rate spread relative to the prevailing market rate signals pricing risk. Rate
weighting: <4% = 0.2, 4–6% = 0.5, 6–8% = 0.8, >8% = 1.0. In a high-rate
environment a fixed macro-stress offset may be applied.

**LEND-004 — Risk tiers and escalation**
Composite risk score determines tier: LOW <0.30, MEDIUM 0.30–0.60,
HIGH 0.60–0.80, CRITICAL >0.80. HIGH and CRITICAL applications must be flagged
for human underwriter review and may not be presented as approved.

**LEND-005 — Human-in-the-loop requirement**
No application is approved by the system. The system produces a recommendation
and a drafted memo; a human loan officer makes the final decision. This applies
to every application regardless of risk tier.

**LEND-006 — Fair lending / prohibited factors**
Credit assessment must be based solely on financial and property attributes.
Protected characteristics (race, ethnicity, sex, age, national origin) must
never influence a score, tier, or recommendation, and must not appear in the
memo. This is a hard compliance requirement.

**LEND-007 — Documentation and auditability**
Every drafted memo must record the computed metrics, the policies applied (by
ID), the risk tier, and whether the case was escalated for review, so any memo
can be reconstructed and audited.
