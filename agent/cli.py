"""Interactive REPL: streams node names, handles HITL interrupts."""
import os
import sys
import uuid

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from agent.graph import builder

HELP = """\
Commands:
  help / ?          this help
  folder <path>     set the folder to organize
  <free text>       a sorting request, e.g. "תסדר לפי סוג קובץ"
  undo              revert the last run          (milestone 2)
  mcp               list active MCP servers      (milestone 4)
  cost              session tokens and cost      (milestone 4)
  exit              quit
"""


def ask_user(payload: dict) -> dict:
    """Answer an interrupt payload from the graph."""
    if payload.get("type") == "approval":
        details = payload.get("details", {})
        print(f"  Planned actions: {details.get('total', 0)}")
        for w in details.get("warnings", []):
            print(f"  [WARN] {w}")
        answer = input("  Proceed? [Y/N] > ").strip().lower()
        return {"approved": answer == "y"}
    raise ValueError(f"Unknown interrupt type: {payload.get('type')}")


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
    elif values.get("intent") and values["intent"]["status"] != "ok":
        print(values["intent"].get("message") or "This request is out of scope.")
    elif not values.get("approved"):
        print("Cancelled. No files were moved.")
    else:
        print("-" * 46)
        print(values["messages"][-1].content)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    app = builder.compile(checkpointer=MemorySaver())
    folder = os.getcwd()
    print("File Organizer Agent. Type 'help' for commands.")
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
        if cmd in ("exit", "quit"):
            break
        elif cmd in ("help", "?"):
            print(HELP)
        elif cmd == "folder":
            if os.path.isdir(arg.strip().strip('"')):
                folder = os.path.abspath(arg.strip().strip('"'))
            else:
                print(f"[ERROR] Folder not found: {arg}")
        elif cmd in ("undo", "mcp", "cost"):
            print(f"'{cmd}' is not implemented yet.")
        else:
            try:
                run_request(app, folder, line)
            except Exception as exc:  # milestone 4: friendly messages + organizer.log
                print(f"[ERROR] {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
