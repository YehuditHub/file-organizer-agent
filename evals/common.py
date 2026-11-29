"""Shared eval helpers: run the graph in dry-run mode, read usage, score against ground truth.

Dry run: every interrupt gets an automatic answer, and the final approval is always
"no", so execute never runs and no file moves.
"""
import csv
import getpass
import json
import os
import tempfile
import time
import uuid
from collections import defaultdict

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from agent.graph import builder
from evals.fixtures.make_demo import make_demo

EVALS_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.getenv("EVAL_RESULTS_DIR", os.path.join(EVALS_DIR, "results"))
LLM_NODES = ("scope_intent", "classify", "evaluator")

AUTO_ANSWERS = {
    "clarify": {"answer": "תבחר את הדרך הכי הגיונית לבקשה"},
    "choose_fallback": {"choice": "REVIEW"},
    "move_files": {"approved": False},          # dry run: never execute
}

with open(os.path.join(EVALS_DIR, "pricing_reference.json"), encoding="utf-8") as _f:
    PRICING = json.load(_f)
MODELS = PRICING["models"]
REFERENCE_MODEL = PRICING["reference_model"]
JUDGE_MODEL = PRICING["judge_model"]


def ensure_api_key() -> None:
    if os.getenv("FAKE_LLM") == "1" or os.getenv("OPENROUTER_API_KEY"):
        return
    key = getpass.getpass("OpenRouter API key (hidden, kept in memory only): ").strip()
    if not key:
        raise SystemExit("An OpenRouter API key is needed to run the evals.")
    os.environ["OPENROUTER_API_KEY"] = key


def demo_folder() -> str:
    folder = os.path.join(tempfile.mkdtemp(prefix="organizer-eval-"), "demo")
    make_demo(folder)
    return folder


def load_truth() -> dict:
    with open(os.path.join(EVALS_DIR, "fixtures", "ground_truth.json"), encoding="utf-8") as f:
        return json.load(f)


def run_dry(request: str, folder: str, model: str) -> dict:
    """Run the whole graph once with `model`. Returns final state values and latency."""
    os.environ["ORGANIZER_MODEL"] = model        # read by tools.model_name() inside the nodes
    app = builder.compile(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": str(uuid.uuid4())},
              "run_name": "file-organizer-eval", "tags": ["eval"], "metadata": {"model": model}}
    inputs = {"messages": [HumanMessage(request)], "folder": folder}
    start = time.perf_counter()
    while True:
        app.invoke(inputs, config)
        snapshot = app.get_state(config)
        pending = [i for task in snapshot.tasks for i in task.interrupts]
        if not pending:
            break
        inputs = Command(resume=AUTO_ANSWERS[pending[0].value["action"]])
    return {"values": snapshot.values, "latency": time.perf_counter() - start}


def usage_by_node(values: dict) -> dict[str, list[int]]:
    usage = defaultdict(lambda: [0, 0])
    for m in values.get("messages", []):
        if isinstance(m, AIMessage) and m.usage_metadata:
            usage[m.name][0] += m.usage_metadata["input_tokens"]
            usage[m.name][1] += m.usage_metadata["output_tokens"]
    return dict(usage)


def json_valid(values: dict) -> int:
    """1 if every LLM answer in the run was valid JSON for its schema, else 0."""
    for m in values.get("messages", []):
        if isinstance(m, AIMessage) and m.name in LLM_NODES and not m.response_metadata.get("valid_json"):
            return 0
    return 1


def destinations(values: dict, folder: str) -> dict[str, str]:
    """file name -> destination folder relative to the root, or STAY."""
    out = {}
    for a in values.get("plan", []):
        name = os.path.basename(a["from"])
        out[name] = os.path.relpath(os.path.dirname(a["to"]), folder) if a["action"] == "MOVE" else "STAY"
    return out


def accuracy(values: dict, folder: str, expected: dict[str, list[str]]) -> float:
    dest = destinations(values, folder)
    hits = sum(1 for name, ok in expected.items() if dest.get(name, "STAY") in ok)
    return hits / len(expected)


def plan_summary(values: dict, folder: str, limit: int = 120) -> str:
    lines = [f"{name} -> {where}" for name, where in sorted(destinations(values, folder).items())]
    return "\n".join(lines[:limit]) or "(no plan: the request was refused or not understood)"


def is_rate_limit(exc: Exception) -> bool:
    """429: per-minute or daily limit of free models. Stop and continue in a later run."""
    return getattr(exc, "status_code", None) == 429 or type(exc).__name__ == "RateLimitError"


def read_csv(name: str) -> list[dict]:
    path = os.path.join(RESULTS_DIR, name)
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(name: str, columns: list[str], rows: list[dict]) -> str:
    os.makedirs(RESULTS_DIR, exist_ok=True)
    path = os.path.join(RESULTS_DIR, name)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:   # BOM: Excel shows Hebrew
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path
