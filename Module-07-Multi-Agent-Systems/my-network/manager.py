"""
manager.py - The LangGraph Manager for the Job Application Desk
"""
import operator
import sys
import json
import urllib.request
from typing import Annotated, TypedDict
from pathlib import Path

# Tell Python to look one folder up for the 'shared' module
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shared"))
import setup_env
from langchain_core.messages import HumanMessage
from langgraph.graph import StateGraph, END

# --- A2A Network Helper Functions ---
def fetch_card(base_url: str) -> dict:
    """Fetches the business card over HTTP."""
    req = urllib.request.Request(f"{base_url}/.well-known/agent-card.json")
    with urllib.request.urlopen(req) as response:
        return json.loads(response.read().decode())

def call_desk(base_url: str, text: str) -> str:
    """Sends a JSON-RPC 2.0 SendMessage request over HTTP."""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {"message": {"parts": [{"text": text}]}}
    }
    req = urllib.request.Request(
        base_url, 
        data=json.dumps(payload).encode("utf-8"), 
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req) as response:
        res = json.loads(response.read().decode())
        if "error" in res:
            return f"Error: {res['error']}"
        return res["result"]["task"]["artifacts"][0]["parts"][0]["text"]
# ------------------------------------

# 1. Specialists & Menu
LOCAL_SPECIALISTS = {
    "skills": "which required skills the CV clearly shows",
    "gaps": "which must-haves are missing, and how to close them"
}
MENU = list(LOCAL_SPECIALISTS.keys()) + ["recruiter"]

# 2. State
class State(TypedDict):
    input_text: str
    board: Annotated[list[str], operator.add]
    decision: str

# 3. The Lead Agent (Router)
def lead_decides(state: State):
    prompt = (
        "You are the Lead routing agent. DO NOT review the input yourself.\n"
        "Only choose the specialists needed to handle the input. Reply with names only, separated by spaces.\n"
        "Rules:\n"
        "- If the candidate looks like a strong match, pick 'skills' and 'recruiter'.\n"
        "- If the candidate looks underqualified, pick 'gaps' and 'recruiter'.\n\n"
        f"Available specialists: {MENU}\n\n"
        f"Input:\n{state['input_text']}"
    )
    response = setup_env.graph_llm().invoke([HumanMessage(content=prompt)]).content
    
    # Split the reply into single lowercase words
    chosen = [w for w in response.lower().replace(",", " ").split() if w in MENU]
    if not chosen:
        chosen = ["recruiter"]  # Fallback
        
    return {"board": [f"[lead] routed to: {' '.join(chosen)}"]}

def route_to_specialists(state: State):
    last = state["board"][-1]
    dest = [w for w in MENU if w in last]
    return dest if dest else "lead_summarizes"

# 4. Local Specialists
def specialist_node(name: str, job: str, state: State):
    prompt = (
        f"You are the '{name}' specialist. Your job is: {job}.\n\n"
        f"Input:\n{state['input_text']}\n\n"
        "Keep it to 1-2 lines. Never write a MISSING: line to say that nothing is missing."
    )
    res = setup_env.graph_llm().invoke([HumanMessage(content=prompt)]).content
    return {"board": [f"[{name}] {res.strip()}"]}

def skills(state: State): return specialist_node("skills", LOCAL_SPECIALISTS["skills"], state)
def gaps(state: State): return specialist_node("gaps", LOCAL_SPECIALISTS["gaps"], state)

# 5. Remote Specialist (A2A Call)
def recruiter(state: State):
    try:
        # Check the business card for the right tag
        card = fetch_card("http://127.0.0.1:9999")
        has_tag = any("recruiting" in s.get("tags", []) for s in card.get("skills", []))
        
        if not has_tag:
            return {"board": ["[recruiter] ⛔ the card does not advertise 'recruiting'"]}
            
        # Call the desk
        reply = call_desk("http://127.0.0.1:9999", state["input_text"])
        return {"board": [f"[recruiter] {reply}"]}
    except Exception as e:
        return {"board": [f"[recruiter] FAILED: {e}"]}

# 6. The Decision Maker (Code)
def lead_summarizes(state: State):
    text = "\n".join(state["board"])
    # If any agent wrote a MISSING: line, don't apply yet. Otherwise, apply.
    if "MISSING:" in text:
        decision = "DON'T APPLY YET"
    else:
        decision = "APPLY"
    return {"decision": decision}

# 7. Build the Graph
graph = StateGraph(State)
graph.add_node("lead_decides", lead_decides)
graph.add_node("skills", skills)
graph.add_node("gaps", gaps)
graph.add_node("recruiter", recruiter)
graph.add_node("lead_summarizes", lead_summarizes)

graph.set_entry_point("lead_decides")
graph.add_conditional_edges("lead_decides", route_to_specialists, ["skills", "gaps", "recruiter", "lead_summarizes"])
graph.add_edge("skills", "lead_summarizes")
graph.add_edge("gaps", "lead_summarizes")
graph.add_edge("recruiter", "lead_summarizes")
graph.add_edge("lead_summarizes", END)

app = graph.compile()

# 8. Test Inputs
INPUTS = {
    "match": "Job Ad: Junior Data Analyst. Must have SQL and Python.\nCandidate CV: BSc Computer Science. 2 years writing SQL queries and Python scripts.",
    "stretch": "Job Ad: Senior ML Engineer. Must have PyTorch and 5 years experience.\nCandidate CV: Fresh graduate. Wrote a Python script once."
}
EXPECTED = {
    "match": "APPLY",
    "stretch": "DON'T APPLY YET"
}

if __name__ == "__main__":
    for name, text in INPUTS.items():
        print(f"\n=== RUNNING SCENARIO: {name} ===")
        result = app.invoke({"input_text": text, "board": []}, {"recursion_limit": 10})
        
        print("\n--- WHITEBOARD ---")
        for line in result.get("board", []):
            print(line)
        print("------------------")
        
        decision = result.get("decision", "ERROR")
        print(f"expected {EXPECTED[name]!r}, got {decision!r}")