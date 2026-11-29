"""Interactive REPL: streams node names, handles HITL interrupts, cost, undo, errors."""
import getpass
import logging
import os
import re
import sys
import uuid
from collections import defaultdict

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from agent import tools
from agent.graph import builder

log = logging.getLogger("organizer")

HELP = """\
Commands:
  help / ?          this help
  folder <path>     set the folder to organize
  <free text>       a sorting request on the current folder, e.g.:
                      תסדר לפי סוג קובץ
                      לפי שנה וחודש
                      תפריד בין בית לעבודה
                      רק את הקבצים האישיים לתיקיית בית
                      כל הקבצים של דנה לתיקייה שלה
                    a folder can also be named inside the request: ...בתיקייה "C:\\Users\\me\\Downloads"
  undo              revert the last run in the current folder
  mcp               list active MCP servers and their tools
  cost              tokens and cost for this session
  exit              quit
The agent never deletes files: it only creates folders and moves files, after you approve.
"""


# ---------- Cost ----------

class CostTracker:
    """Token usage and cost, computed from usage_metadata of the LLM messages of each run."""

    def __init__(self):
        self.session = defaultdict(lambda: [0, 0, 0.0, 0.0])   # node -> in, out, actual, theoretical
        self.unknown_price = False

    def add_run(self, messages: list) -> str | None:
        run = defaultdict(lambda: [0, 0, 0.0, 0.0])
        for m in messages:
            if not isinstance(m, AIMessage) or not m.usage_metadata:
                continue
            tin, tout = m.usage_metadata["input_tokens"], m.usage_metadata["output_tokens"]
            actual, theoretical = tools.cost_of(m.response_metadata.get("model_name", ""), tin, tout)
            if actual is None:
                self.unknown_price = True
            for totals in (run[m.name], self.session[m.name]):
                totals[0] += tin
                totals[1] += tout
                totals[2] += actual or 0.0
                totals[3] += theoretical or 0.0
        return self.format(run) if run else None

    def format(self, by_node: dict) -> str:
        tin = sum(v[0] for v in by_node.values())
        tout = sum(v[1] for v in by_node.values())
        actual = sum(v[2] for v in by_node.values())
        theoretical = sum(v[3] for v in by_node.values())
        nodes = " · ".join(f"{n} ${v[2]:.4f}" for n, v in by_node.items())
        line = f"Tokens: {tin:,} in / {tout:,} out · Cost: ${actual:.4f} ({nodes})"
        if theoretical > actual:
            line += f" · theoretical (paid price): ${theoretical:.4f}"
        if self.unknown_price:
            line += " · some prices unknown (offline?)"
        return line

    def summary(self) -> str:
        return self.format(self.session) if self.session else "No LLM calls in this session yet."


# ---------- Errors ----------

def friendly_error(exc: Exception) -> str:
    """One line with the reason and what to do. The full traceback goes to organizer.log."""
    import openai

    if isinstance(exc, openai.AuthenticationError):
        return "OpenRouter rejected the API key (401). Check the key and restart."
    if isinstance(exc, openai.PermissionDeniedError) or getattr(exc, "status_code", None) == 402:
        return "No credit on the OpenRouter account (402). Add credit or choose a ':free' model (ORGANIZER_MODEL)."
    if isinstance(exc, openai.RateLimitError):
        return "The model is busy or rate-limited (429), also after retries. Wait a minute or switch model (ORGANIZER_MODEL)."
    if isinstance(exc, openai.NotFoundError):
        return f"Model not found on OpenRouter: {tools.model_name()}. Set ORGANIZER_MODEL to a valid model id."
    if isinstance(exc, (openai.APIConnectionError, openai.APITimeoutError)):
        return "Cannot reach OpenRouter. Check the internet connection and try again."
    if isinstance(exc, PermissionError):
        return f"No permission to access: {exc.filename or exc}"
    if isinstance(exc, RuntimeError):
        return str(exc)
    return f"Unexpected error ({type(exc).__name__}). Details in organizer.log"


# ---------- HITL ----------

def ask_fallback(details: dict) -> dict:
    print(f"  {details['count']} files with low confidence, e.g. {', '.join(details['files'][:3])}")
    print("  What to do with them?")
    while True:
        answer = input("  [R] Review folder   [K] Keep in place   [T] Choose target  > ").strip().lower()
        if answer == "r":
            return {"choice": "REVIEW"}
        if answer == "k":
            return {"choice": "KEEP"}
        if answer == "t":
            target = input("  Target folder (inside the current folder) > ").strip().strip('"')
            return {"choice": "TARGET", "target_path": target}


def ask_approval(details: dict) -> dict:
    for folder, count in details["by_folder"].items():
        print(f"  {folder + os.sep:<30} {count} files")
    print(f"  (unchanged: {details['unchanged']})")
    for w in details["warnings"]:
        print(f"  [WARN] {w}")
    shown = details["actions"][:10]
    while True:
        for a in shown:
            print(f"    {a['from']}  ->  {a['to']}   ({a['reason']})")
        answer = input("  Proceed? [Y/N/A] > ").strip().lower()
        if answer in ("y", "n"):
            return {"approved": answer == "y"}
        if answer == "a":
            shown = details["actions"]


def ask_user(payload: dict) -> dict:
    """Answer an interrupt payload from the graph."""
    if payload.get("action") == "clarify":
        print(f"  {payload['details']['question']}")
        return {"answer": input("  > ").strip()}
    if payload.get("action") == "choose_fallback":
        return ask_fallback(payload["details"])
    if payload.get("action") == "move_files":
        return ask_approval(payload["details"])
    raise ValueError(f"Unknown interrupt: {payload}")


# ---------- Commands ----------

def folder_in_text(text: str) -> str | None:
    """A folder named inside the request: a quoted path or C:\\... without spaces."""
    for quoted, bare in re.findall(r'"([^"]+)"|([A-Za-z]:\\[^\s"]*)', text):
        path = quoted or bare
        if os.path.isdir(path):
            return os.path.abspath(path)
    return None


def run_request(app, folder: str, text: str, costs: CostTracker) -> None:
    config = {"configurable": {"thread_id": str(uuid.uuid4())},
              "run_name": "file-organizer", "tags": ["cli"],
              "metadata": {"model": tools.model_name()}}
    inputs = {"messages": [HumanMessage(text)], "folder": folder}
    resumed_node = None  # on resume LangGraph re-runs the interrupted node; don't print it twice
    try:
        while True:
            for event in app.stream(inputs, config, stream_mode="debug"):
                if event["type"] == "task":
                    name = event["payload"]["name"]
                    if name != resumed_node:
                        print(f"[INFO] Entering Node: {name}")
                    resumed_node = None
            snapshot = app.get_state(config)
            pending = [(task.name, i) for task in snapshot.tasks for i in task.interrupts]
            if not pending:
                break
            resumed_node, interrupt_ = pending[0]
            inputs = Command(resume=ask_user(interrupt_.value))
    finally:   # report the cost of LLM calls that ran, also when a later step failed
        cost_line = costs.add_run(app.get_state(config).values.get("messages", []))

    values = snapshot.values
    if values.get("error"):
        print(f"[ERROR] {values['error']}")
    elif values.get("intent") and values["intent"]["status"] == "needs_clarification":
        print("Still not clear how to sort. Try e.g.: 'sort by type', 'by year', 'home vs. work'.")
    elif values.get("intent") and values["intent"]["status"] != "ok":
        print(values["intent"].get("message") or "This request is out of scope.")
    elif not any(a["action"] == "MOVE" for a in values.get("plan", [])):
        print("Nothing to move: every file is already in place.")
    elif not values.get("approved"):
        print("Cancelled. No files were moved.")
    else:
        print("-" * 46)
        print(values["messages"][-1].content)
    if cost_line:
        print(cost_line)


def undo(folder: str) -> None:
    journal = tools.last_journal(folder)
    if not journal:
        print("Nothing to undo in this folder.")
        return
    print(f"Last run: {os.path.basename(journal)}")
    print(f"  {tools.count_moved(journal)} files will go back to where they were.")
    if input("  Proceed? [Y/N] > ").strip().lower() != "y":
        print("Undo cancelled.")
        return
    result = tools.undo_journal(journal)
    print(f"Undo done. {result['restored']} restored · {len(result['skipped'])} skipped")
    for s in result["skipped"]:
        print(f"  [SKIPPED] {s['file']}: {s['error']}")


def show_mcp(folder: str) -> None:
    print("Active MCP servers:")
    print(f"  organizer   local · stdio · no auth · root: {folder}")
    for name, description in tools.mcp_tools(folder):
        print(f"    - {name:<12} {description}")


def ensure_api_key() -> None:
    """No key in the environment -> ask once. Kept in memory for this session only."""
    if os.getenv("FAKE_LLM") == "1":
        print("Model: fake (FAKE_LLM=1)")
        return
    if not os.getenv("OPENROUTER_API_KEY"):
        prompt = "OpenRouter API key (input hidden, kept for this session only): "
        # getpass reads the keyboard directly; with piped input (tests) read stdin instead
        key = (getpass.getpass(prompt) if sys.stdin.isatty() else input(prompt)).strip()
        if key:
            os.environ["OPENROUTER_API_KEY"] = key
    print(f"Model: {tools.model_name()}")


def main() -> None:
    for stream in (sys.stdin, sys.stdout):   # Hebrew also when input is piped (the exe ignores PYTHONIOENCODING)
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    logging.basicConfig(filename="organizer.log", encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    app = builder.compile(checkpointer=MemorySaver())
    costs = CostTracker()
    folder = os.getcwd()
    print("File Organizer Agent. Type 'help' for commands.")
    ensure_api_key()
    if os.getenv("LANGSMITH_TRACING", "").lower() == "true" and os.getenv("LANGSMITH_API_KEY"):
        print(f"LangSmith tracing: on (project {os.getenv('LANGSMITH_PROJECT', 'default')})")

    while True:
        try:
            line = input(f"organizer [{folder}]> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        cmd, _, arg = line.partition(" ")
        cmd = cmd.lower()
        try:
            if cmd in ("exit", "quit"):
                break
            elif cmd in ("help", "?"):
                print(HELP)
            elif cmd == "folder":
                path = arg.strip().strip('"')
                if os.path.isdir(path):
                    folder = os.path.abspath(path)
                else:
                    print(f"[ERROR] Folder not found: {arg}. Check the path and try again.")
            elif cmd == "undo":
                undo(folder)
            elif cmd == "mcp":
                show_mcp(folder)
            elif cmd == "cost":
                print(costs.summary())
            else:
                folder = folder_in_text(line) or folder
                run_request(app, folder, line, costs)
        except KeyboardInterrupt:
            print("\nStopped. No further files will be moved.")
        except Exception as exc:
            log.exception("command failed: %s", line)
            print(f"[ERROR] {friendly_error(exc)}")


if __name__ == "__main__":
    main()
