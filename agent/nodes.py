"""Graph state, schemas and nodes.

Milestone 1: intake is real; every other node is a stub that returns fixed data.
LLM nodes already go through get_llm(), so FAKE_LLM=1 runs them offline.
"""
import json
import os
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import MessagesState
from langgraph.types import Command, interrupt
from pydantic import BaseModel

from agent.tools import get_llm


# ---------- State and schemas ----------

class Intent(BaseModel):
    status: Literal["ok", "out_of_scope", "needs_clarification"]
    message: str | None = None                    # refusal reason / clarification question
    levels: list[Literal["type", "category", "year", "month"]] = []   # 1-3, ordered
    categories: list[str] = ["עבודה", "בית", "חשבוניות", "תמונות", "אחר"]
    only: list[str] | None = None                 # only these categories move, the rest NOOP
    keyword_rules: dict[str, str] = {}            # keyword -> category
    fallback: Literal["REVIEW", "KEEP", "TARGET"] | None = None   # None = ask the user
    target_path: str | None = None                # when fallback == TARGET
    recursive: bool = False


class State(MessagesState):          # messages: required by the Safe-Agents platform
    folder: str
    intent: dict | None              # Intent.model_dump()
    files: list[dict]                # name, ext, path, size, mtime
    classified: list[dict]           # + category, confidence, reason, source
    plan: list[dict]                 # from, to, action, reason, confidence
    eval_feedback: list[str]
    eval_retries: int                # max 1
    approved: bool
    results: list[dict]
    journal_path: str | None
    error: str | None


# ---------- Nodes ----------

SYSTEM_DIRS = [
    os.environ.get("SystemRoot", r"C:\Windows"),
    os.environ.get("ProgramFiles", r"C:\Program Files"),
    os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    os.environ.get("ProgramData", r"C:\ProgramData"),
]


def intake(state: State) -> dict:
    """[DET] The folder must exist, be a directory and not be a system folder."""
    folder = state.get("folder") or ""
    if not folder:
        return {"error": "No folder set. Use: folder <path>"}
    path = os.path.normcase(os.path.abspath(folder))
    if not os.path.isdir(path):
        return {"error": f"Folder not found: {folder}"}
    for sys_dir in SYSTEM_DIRS:
        sys_dir = os.path.normcase(os.path.abspath(sys_dir))
        if path == sys_dir or path.startswith(sys_dir + os.sep):
            return {"error": f"System folders are not allowed: {folder}"}
    return {"folder": os.path.abspath(folder), "error": None}


def scope_intent(state: State) -> dict:
    """[LLM] GuardRail + intent parser. Stub: fake LLM always answers 'sort by type'."""
    fake = Intent(status="ok", levels=["type"]).model_dump_json()
    llm = get_llm(fake_responses=[fake])
    request = state["messages"][-1].content
    reply = llm.invoke([SystemMessage("Parse the file-sorting request into JSON."),
                        HumanMessage(request)])
    intent = Intent.model_validate_json(reply.content)
    return {"intent": intent.model_dump(), "messages": [reply]}


def scan(state: State) -> dict:
    """[MCP list_files] Stub until milestone 2."""
    return {"files": []}


def classify(state: State) -> dict:
    """[rules + LLM for ambiguous files] Stub until milestone 2/3."""
    return {"classified": []}


def plan(state: State) -> dict:
    """[DET + HITL fallback] Stub until milestone 2."""
    return {"plan": []}


def safety_gate(state: State) -> dict:
    """[DET gate] Stub until milestone 2."""
    return {}


def evaluator(state: State) -> Command[Literal["classify", "approval"]]:
    """[LLM] Checks the plan against the request. At most one retry back to classify."""
    llm = get_llm(fake_responses=['{"status": "pass", "issues": []}'])
    reply = llm.invoke([SystemMessage("Check the plan against the request. Answer JSON."),
                        HumanMessage(json.dumps(state.get("plan", []), ensure_ascii=False))])
    issues = json.loads(reply.content).get("issues", [])
    update = {"eval_feedback": issues, "messages": [reply]}
    if issues and state.get("eval_retries", 0) == 0:
        return Command(goto="classify", update={**update, "eval_retries": 1})
    return Command(goto="approval", update=update)


def approval(state: State) -> dict:
    """[HITL] Show the plan and wait for {"approved": bool}."""
    plan_ = state.get("plan", [])
    decision = interrupt({
        "type": "approval",
        "action": "move_files",
        "details": {
            "total": len(plan_),
            "sample": plan_[:10],
            "warnings": state.get("eval_feedback", []),
        },
    })
    return {"approved": bool(decision.get("approved"))}


def execute(state: State) -> dict:
    """[MCP move_file + journal] Stub until milestone 2."""
    return {"results": []}


def report(state: State) -> dict:
    """[DET] Final summary message."""
    results = state.get("results", [])
    moved = sum(1 for r in results if r.get("status") == "moved")
    failed = sum(1 for r in results if r.get("status") == "failed")
    return {"messages": [AIMessage(f"Done. {moved} moved · {failed} failed")]}


# ---------- Routing ----------

def route_after_intake(state: State) -> str:
    return "end" if state.get("error") else "scope_intent"


def route_after_scope(state: State) -> str:
    # needs_clarification gets its own interrupt loop in milestone 3
    return "scan" if state["intent"]["status"] == "ok" else "end"


def route_after_approval(state: State) -> str:
    return "execute" if state.get("approved") else "end"
