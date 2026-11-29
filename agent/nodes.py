"""Graph state, schemas and nodes.

Milestone 2: the deterministic core is real (scan, rule classification, plan,
safety_gate, execute + journal). scope_intent and evaluator still use a fake
LLM answer; they become real LLM calls in milestone 3.
"""
import json
import os
from collections import Counter
from datetime import datetime
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import MessagesState
from langgraph.types import Command, interrupt
from pydantic import BaseModel

from agent import tools

LOW_CONFIDENCE = 0.6
REVIEW_FOLDER = "_לבדיקה"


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
    classified: list[dict]           # + type, category, confidence, reason, source
    plan: list[dict]                 # from, to, action, reason, confidence
    eval_feedback: list[str]
    eval_retries: int                # max 1
    approved: bool
    results: list[dict]              # from, to, status, error
    journal_path: str | None
    error: str | None


# ---------- 1. intake ----------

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
    if not os.path.isdir(folder):
        return {"error": f"Folder not found: {folder}"}
    for sys_dir in SYSTEM_DIRS:
        if tools.is_inside(folder, sys_dir):
            return {"error": f"System folders are not allowed: {folder}"}
    return {"folder": os.path.abspath(folder), "error": None}


# ---------- 2. scope_intent ----------

def _fake_intent(request: str) -> Intent:
    """FAKE_LLM stand-in for the real parser: picks levels by simple keywords."""
    r = request.lower()
    levels = []
    if any(w in r for w in ("סוג", "type")):
        levels.append("type")
    if any(w in r for w in ("בית", "עבודה", "קטגורי", "category")):
        levels.append("category")
    if any(w in r for w in ("שנה", "שנים", "year")):
        levels.append("year")
    if any(w in r for w in ("חודש", "month")):
        levels.append("month")
    return Intent(status="ok", levels=levels[:3] or ["type"])


def scope_intent(state: State) -> dict:
    """[LLM] GuardRail + intent parser. Still a fake answer until milestone 3."""
    request = state["messages"][-1].content
    llm = tools.get_llm(fake_responses=[_fake_intent(request).model_dump_json()])
    reply = llm.invoke([SystemMessage("Parse the file-sorting request into JSON."),
                        HumanMessage(request)])
    intent = Intent.model_validate_json(reply.content)
    return {"intent": intent.model_dump(), "messages": [reply]}


# ---------- 3. scan ----------

def scan(state: State) -> dict:
    """[MCP list_files] Read the file list through the MCP server."""
    [res] = tools.mcp_call(state["folder"], [
        ("list_files", {"recursive": state["intent"]["recursive"]}),
    ])
    if not res["ok"]:
        return {"error": f"Could not read the folder: {res['error']}"}
    return {"files": res["data"]["files"]}


# ---------- 4. classify ----------

def classify(state: State) -> dict:
    """[rules] Type by extension; category by keywords (LLM for the rest in milestone 3)."""
    intent = state["intent"]
    needs_category = "category" in intent["levels"]
    classified = []
    for f in state["files"]:
        item = {**f, "type": tools.file_type(f["ext"]), "category": None,
                "confidence": 1.0, "reason": "by extension", "source": "rule"}
        if needs_category:
            category, confidence, reason = tools.category_by_rules(
                f["name"], f["ext"], intent["categories"], intent["keyword_rules"])
            item.update(category=category, confidence=confidence, reason=reason)
        classified.append(item)
    return {"classified": classified}


# ---------- 5. plan ----------

def _dest_dir(root: str, f: dict, levels: list[str]) -> str:
    t = datetime.fromtimestamp(f["mtime"])
    values = {"type": f["type"], "category": f["category"],
              "year": str(t.year), "month": f"{t.month:02d}"}
    return os.path.join(root, *(values[level] for level in levels))


def _ask_fallback(intent: dict, low: list[dict]) -> dict:
    """[HITL] Ask what to do with low-confidence files, unless the request already said."""
    if intent["fallback"]:
        return intent
    answer = interrupt({
        "type": "approval",
        "action": "choose_fallback",
        "details": {"count": len(low), "files": [f["name"] for f in low[:10]],
                    "options": ["REVIEW", "KEEP", "TARGET"]},
    })
    # CLI sends {"choice": ...}; a plain {"approved": bool} (Safe-Agents) maps to REVIEW / KEEP
    choice = answer.get("choice") or ("REVIEW" if answer.get("approved") else "KEEP")
    return {**intent, "fallback": choice, "target_path": answer.get("target_path")}


def plan(state: State) -> dict:
    """[DET + HITL] Build MOVE / NOOP actions with a target path for every file."""
    root, intent = state["folder"], state["intent"]
    only = intent["only"]
    low = [f for f in state["classified"] if f["confidence"] < LOW_CONFIDENCE]
    if low:
        intent = _ask_fallback(intent, low)

    actions = []
    for f in state["classified"]:
        action = {"action": "MOVE", "from": f["path"], "to": None,
                  "reason": f["reason"], "confidence": f["confidence"]}
        if f["confidence"] < LOW_CONFIDENCE:
            if intent["fallback"] == "KEEP":
                action.update(action="NOOP", reason="low confidence, kept in place")
            elif intent["fallback"] == "TARGET":
                target = os.path.join(root, intent["target_path"] or REVIEW_FOLDER)
                action.update(to=os.path.join(target, f["name"]), reason="low confidence, user target")
            else:
                action.update(to=os.path.join(root, REVIEW_FOLDER, f["name"]),
                              reason="low confidence, sent for review")
        elif only and f["category"] not in only:
            action.update(action="NOOP", reason=f"not in {only}")
        else:
            action["to"] = os.path.join(_dest_dir(root, f, intent["levels"]), f["name"])

        if action["action"] == "MOVE" and os.path.normcase(os.path.dirname(action["to"])) \
                == os.path.normcase(os.path.dirname(f["path"])):
            action.update(action="NOOP", to=None, reason="already in place")
        actions.append(action)
    return {"plan": actions, "intent": intent}


# ---------- 6. safety_gate ----------

def _free_name(path: str, taken: set[str]) -> str:
    """No overwrite: 'a.pdf' -> 'a (1).pdf' if the name is used on disk or in this plan."""
    stem, ext = os.path.splitext(path)
    n, candidate = 0, path
    while os.path.normcase(candidate) in taken or os.path.exists(candidate):
        n += 1
        candidate = f"{stem} ({n}){ext}"
    return candidate


def safety_gate(state: State) -> dict:
    """[DET gate] Only MOVE/NOOP, every target inside the root, no overwrite."""
    root = state["folder"]
    taken, checked = set(), []
    for a in state["plan"]:
        if a["action"] not in ("MOVE", "NOOP"):
            return {"error": f"Blocked: forbidden action '{a['action']}'"}
        if a["action"] == "MOVE":
            if not tools.is_inside(a["to"], root) or not tools.is_inside(a["from"], root):
                return {"error": f"Blocked: target outside the folder: {a['to']}"}
            a = {**a, "to": _free_name(os.path.abspath(a["to"]), taken)}
            taken.add(os.path.normcase(a["to"]))
        checked.append(a)
    return {"plan": checked, "error": None}


# ---------- 7. evaluator ----------

def evaluator(state: State) -> Command[Literal["classify", "approval"]]:
    """[LLM] Checks the plan against the request. At most one retry back to classify."""
    llm = tools.get_llm(fake_responses=['{"status": "pass", "issues": []}'])
    reply = llm.invoke([SystemMessage("Check the plan against the request. Answer JSON."),
                        HumanMessage(json.dumps(state.get("plan", []), ensure_ascii=False))])
    issues = json.loads(reply.content).get("issues", [])
    update = {"eval_feedback": issues, "messages": [reply]}
    if issues and state.get("eval_retries", 0) == 0:
        return Command(goto="classify", update={**update, "eval_retries": 1})
    return Command(goto="approval", update=update)


# ---------- 8. approval ----------

def approval(state: State) -> dict:
    """[HITL] Show the plan and wait for {"approved": bool}."""
    root = state["folder"]
    moves = [a for a in state["plan"] if a["action"] == "MOVE"]
    if not moves:
        return {"approved": False}
    by_folder = Counter(os.path.relpath(os.path.dirname(a["to"]), root) for a in moves)
    decision = interrupt({
        "type": "approval",
        "action": "move_files",
        "details": {
            "by_folder": dict(sorted(by_folder.items())),
            "unchanged": len(state["plan"]) - len(moves),
            "actions": [{"from": os.path.relpath(a["from"], root),
                         "to": os.path.relpath(a["to"], root),
                         "reason": a["reason"]} for a in moves],
            "warnings": state.get("eval_feedback", []),
        },
    })
    return {"approved": bool(decision.get("approved"))}


# ---------- 9. execute ----------

def execute(state: State) -> dict:
    """[MCP make_dir + move_file] Move approved files and write the journal for undo."""
    root = state["folder"]
    moves = [a for a in state["plan"] if a["action"] == "MOVE"]
    dirs = sorted({os.path.dirname(a["to"]) for a in moves})
    calls = [("make_dir", {"path": d}) for d in dirs] + \
            [("move_file", {"src": a["from"], "dst": a["to"]}) for a in moves]
    out = tools.mcp_call(root, calls)

    created = [c for r in out[:len(dirs)] if r["ok"] for c in r["data"]["created"]]
    results = [{"from": a["from"], "to": a["to"],
                "status": "moved" if r["ok"] else "failed",
                "error": None if r["ok"] else r["error"]}
               for a, r in zip(moves, out[len(dirs):])]
    journal = tools.write_journal(root, {
        "root": root,
        "request": state["messages"][0].content,
        "intent": state["intent"],
        "approved": True,
        "created_dirs": created,
        "moves": results,
    })
    return {"results": results, "journal_path": journal}


# ---------- 10. report ----------

def report(state: State) -> dict:
    """[DET] Final summary message."""
    results = state.get("results", [])
    moved = sum(1 for r in results if r["status"] == "moved")
    failed = [r for r in results if r["status"] == "failed"]
    unchanged = sum(1 for a in state["plan"] if a["action"] == "NOOP")
    lines = [f"Done. {moved} moved · {len(failed)} failed · {unchanged} unchanged"
             + (" · type 'undo' to revert" if moved else "")]
    lines += [f"  [FAILED] {os.path.basename(r['from'])}: {r['error']}" for r in failed]
    return {"messages": [AIMessage("\n".join(lines))]}


# ---------- Routing ----------

def route_after_intake(state: State) -> str:
    return "end" if state.get("error") else "scope_intent"


def route_after_scope(state: State) -> str:
    # needs_clarification gets its own interrupt loop in milestone 3
    return "scan" if state["intent"]["status"] == "ok" else "end"


def route_on_error(next_node: str):
    def route(state: State) -> str:
        return "end" if state.get("error") else next_node
    return route


def route_after_approval(state: State) -> str:
    return "execute" if state.get("approved") else "end"
