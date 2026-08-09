"""
Grounding check: every number the LLM writes in a memo must trace back to a
number already present in the `facts` dict it was given (app/nodes.py's
draft_memo_node builds that dict; app/llm.py's SYSTEM_PROMPT rule #3 tells
the model never to invent, estimate, or change a number).

Phase 13 Part B promoted this check into app/guardrails.py, since it now
also gates production output (not just this eval) -- this module re-exports
it so eval/run.py keeps using the exact same logic the API guards with,
rather than two implementations that could quietly drift apart.
"""

from app.guardrails import (  # noqa: F401
    build_allowed_numbers,
    DEFAULT_GROUNDING_TOLERANCE as DEFAULT_TOLERANCE,
    extract_numbers,
    ungrounded_numbers,
)
