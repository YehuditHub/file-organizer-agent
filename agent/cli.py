"""Interactive REPL: streams node names, handles HITL interrupts, undo."""
import getpass
import os
import sys
import uuid

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from agent import tools
from agent.graph import builder

HELP = """\
Commands:
  help / ?          this help
  folder <path>     set the folder to organize
  <free text>       a sorting request, e.g. "תסדר לפי סוג קובץ"
  undo              revert the last run in the current folder
  mcp               list active MCP servers      (milestone 4)
  cost              session tokens and cost      (milestone 4)
  exit              quit
"""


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


def run_request(app, folder: str, text: str) -> None:
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    inputs = {"messages": [HumanMessage(text)], "folder": folder}
    resumed_node = None  # on resume LangGraph re-runs the interrupted node; don't print it twice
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
    app = builder.compile(checkpointer=MemorySaver())
    folder = os.getcwd()
    print("File Organizer Agent. Type 'help' for commands.")
    ensure_api_key()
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
                    print(f"[ERROR] Folder not found: {arg}")
            elif cmd == "undo":
                undo(folder)
            elif cmd in ("mcp", "cost"):
                print(f"'{cmd}' is not implemented yet.")
            else:
                run_request(app, folder, line)
        except Exception as exc:  # milestone 4: friendly messages + organizer.log
            print(f"[ERROR] {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
