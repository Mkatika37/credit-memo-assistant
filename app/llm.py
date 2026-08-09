import os
import json
from dotenv import load_dotenv
from langchain_core.messages import SystemMessage, HumanMessage

load_dotenv()

SYSTEM_PROMPT = """You are an AI Credit Memo Assistant.
Your task is to draft a professional credit memo based strictly on the facts provided.

RULES:
1. Use ONLY the provided facts.
2. When referencing a policy limit or rule, you MUST cite the relevant policy ID in brackets (e.g., [LEND-002]).
3. NEVER invent, estimate, or change any numbers.
4. Keep the memo concise, under ~220 words.
5. If a critical fact is missing, state clearly that it is missing rather than guessing.
6. Do not include a conversational preamble; just return the drafted memo.
7. If 'evidence_gathered' is non-empty, list the supporting documents reviewed.
8. If 'discrepancies' is non-empty, state each one plainly: the stated figure,
   the verified figure, and the recomputed metric -- using ONLY the numbers
   already given to you in 'discrepancies'. Never compute or restate a number
   that isn't already there.
"""

def get_llm():
    provider = os.getenv("LLM_PROVIDER", "anthropic").lower()
    
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key or api_key == "your_anthropic_api_key_here":
            raise ValueError("Please set a valid ANTHROPIC_API_KEY in your .env file.")
        # Try to use claude-3-5-sonnet, if not supported change to an available one
        return ChatAnthropic(api_key=api_key, model_name="claude-3-5-sonnet-20240620", max_tokens=400)
    
    elif provider == "openai":
        from langchain_openai import ChatOpenAI
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key or api_key == "your_openai_api_key_here":
            raise ValueError("Please set a valid OPENAI_API_KEY in your .env file.")
        return ChatOpenAI(api_key=api_key, model="gpt-4o", max_tokens=400)
        
    else:
        raise ValueError(f"Unsupported LLM provider: {provider}")

def draft_memo(facts: dict):
    """
    Drafts a credit memo using the configured LLM.
    `facts` should contain metrics, risk_tier, and relevant policies.

    Returns (memo_text, raw_response) -- the raw AIMessage is returned
    alongside the text so callers can pull real token usage off it
    (app.observability.record_llm_call) without a second API call.
    """
    llm = get_llm()

    facts_str = json.dumps(facts, indent=2)
    prompt = f"Please draft a credit memo using the following facts:\n\n{facts_str}"

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=prompt)
    ]

    response = llm.invoke(messages)
    return response.content.strip(), response


async def draft_memo_async(facts: dict):
    """
    Phase 14 Part 8: async twin of draft_memo(), used by app.nodes.draft_memo_node
    (the real request path) so the LLM call actually releases the event loop
    while waiting on the provider instead of blocking a worker thread for it.
    draft_memo() itself is unchanged and still used directly by
    scripts/token_optimization_demo.py, which has no reason to be async.
    """
    llm = get_llm()

    facts_str = json.dumps(facts, indent=2)
    prompt = f"Please draft a credit memo using the following facts:\n\n{facts_str}"

    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=prompt)
    ]

    response = await llm.ainvoke(messages)
    return response.content.strip(), response


IMPACT_REPORT_SYSTEM_PROMPT = """You are an AI risk-analytics assistant drafting a
policy-impact report for a risk officer, based on a deterministic portfolio
re-scoring simulation that has already been run in Python.

RULES:
1. Use ONLY the provided facts -- every count, dollar figure, and percentage
   in 'summary' was already computed deterministically. NEVER compute, estimate,
   or restate a number that isn't already there, and never invent a new one.
2. State plainly: total loans in the portfolio, how many change tier, the
   total dollar exposure newly flagged, and which segment (metric and band)
   is driving the change, using only 'summary's numbers.
3. Reference the specific policy threshold(s) that changed (name and old/new
   value, from 'policy_change').
4. Keep it concise, under ~250 words, in plain language suitable to bring to
   a risk committee.
5. End with this exact sentence, verbatim: "This is a simulation to inform a
   human decision -- no loan's status changes as a result."
6. Do not include a conversational preamble; just return the drafted report.
"""


IMPACT_REPORT_DISCLAIMER = (
    "This is a simulation to inform a human decision -- no loan's status changes as a result."
)


async def draft_impact_report_async(facts: dict) -> str:
    """
    Drafts a policy-impact report using the configured LLM.
    `facts` should contain the policy change requested and the deterministic
    impact summary (app.policy_impact.summarize_impact's output) -- the LLM
    only narrates these already-computed numbers.

    Phase 14 Part 8: async (uses ainvoke) since this is called from
    app.policy_impact.run_policy_impact_from_changes, part of the real
    request path (POST /policy-impact). No sync caller exists for this
    function outside tests, so it was converted in place rather than kept
    alongside a separate sync copy.
    """
    llm = get_llm()

    facts_str = json.dumps(facts, indent=2)
    prompt = f"Please draft a policy-impact report using the following facts:\n\n{facts_str}"

    messages = [
        SystemMessage(content=IMPACT_REPORT_SYSTEM_PROMPT),
        HumanMessage(content=prompt)
    ]

    response = await llm.ainvoke(messages)
    report = response.content.strip()

    # Compliance-critical: don't rely on the LLM alone to include this every
    # time. If it dropped or reworded the disclaimer, append it verbatim.
    if IMPACT_REPORT_DISCLAIMER not in report:
        report = f"{report}\n\n{IMPACT_REPORT_DISCLAIMER}"
    return report
