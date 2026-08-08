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

def draft_memo(facts: dict) -> str:
    """
    Drafts a credit memo using the configured LLM.
    `facts` should contain metrics, risk_tier, and relevant policies.
    """
    llm = get_llm()
    
    facts_str = json.dumps(facts, indent=2)
    prompt = f"Please draft a credit memo using the following facts:\n\n{facts_str}"
    
    messages = [
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=prompt)
    ]
    
    response = llm.invoke(messages)
    return response.content.strip()
