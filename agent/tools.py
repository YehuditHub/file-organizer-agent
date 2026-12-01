"""Shared helpers: LLM factory, MCP client, classification rules, journal / undo."""
import asyncio
import glob
import json
import os
import sys
from datetime import datetime

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
JOURNAL_DIR = ".organizer"
DEFAULT_MODEL = "nvidia/nemotron-3.5-super-vl:free"   # free; tested against OpenRouter


# ---------- LLM ----------

def model_name(config: dict | None = None) -> str:
    """Model id: the platform's config["configurable"]["model"], else ORGANIZER_MODEL, else the default.
    Read at call time, so the CLI / evals can switch models."""
    configured = ((config or {}).get("configurable") or {}).get("model")
    return configured or os.getenv("ORGANIZER_MODEL", DEFAULT_MODEL)


def get_llm(model: str | None = None):
    """Return the chat model. Called inside nodes only, never at import time."""
    from langchain_openai import ChatOpenAI
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("No OpenRouter API key. Restart and enter it, or set OPENROUTER_API_KEY.")
    return ChatOpenAI(
        model=model or model_name(),
        base_url=OPENROUTER_BASE_URL,
        api_key=key,
        temperature=0,
        stream_usage=True,
        max_retries=3,        # the OpenAI client retries 429 / 5xx with exponential backoff
        timeout=90,
    )


# ---------- Pricing (used by the CLI and the evals, never inside nodes) ----------

REFERENCE_MODEL = "anthropic/claude-haiku-5.5"   # theoretical price when a free model has no paid twin
_prices: dict | None = None


def load_prices() -> dict[str, tuple[float, float]]:
    """USD per token (prompt, completion) for every OpenRouter model. Fetched once per session."""
    global _prices
    if _prices is None:
        import urllib.request
        try:
            with urllib.request.urlopen(f"{OPENROUTER_BASE_URL}/models", timeout=15) as resp:
                data = json.load(resp)["data"]
            _prices = {m["id"]: (float(m["pricing"]["prompt"]), float(m["pricing"]["completion"]))
                       for m in data if float(m["pricing"]["prompt"]) >= 0}
        except Exception:
            _prices = {}          # offline: costs are shown as unknown
    return _prices


def cost_of(model: str, tokens_in: int, tokens_out: int,
            reference: str = REFERENCE_MODEL) -> tuple[float | None, float | None]:
    """(actual, theoretical) cost in USD. For a ':free' model the theoretical cost uses the
    same model without ':free', or the reference model if there is no paid version."""
    prices = load_prices()

    def price(model_id):
        p = prices.get(model_id)
        return tokens_in * p[0] + tokens_out * p[1] if p else None

    actual = price(model)
    if model.endswith(":free"):
        theoretical = price(model[:-len(":free")])
        if theoretical is None:
            theoretical = price(reference)
    else:
        theoretical = actual
    return actual, theoretical


async def _mcp_tools(root: str) -> list:
    from langchain_mcp_adapters.client import MultiServerMCPClient
    return await MultiServerMCPClient(mcp_connections(root)).get_tools()


def mcp_tools(root: str) -> list[tuple[str, str]]:
    """(name, description) of every tool on the local MCP server."""
    return [(t.name, (t.description or "").strip().splitlines()[0]) for t in asyncio.run(_mcp_tools(root))]


def ask_llm(node: str, schema, messages: list, fake, describe, config: dict | None = None):
    """One structured LLM call.

    Returns (parsed, message): `parsed` is a `schema` instance, or None if the answer was
    not valid. `message` is an AIMessage named after the node: its text is `describe(parsed)`
    (a short line the user can read in the chat), and it carries the call's usage_metadata,
    so cost can be computed per node, plus response_metadata["valid_json"] for the evals.
    FAKE_LLM=1 skips the network and returns `fake` (a `schema` instance or a callable
    that builds one), so the graph runs offline.
    """
    from langchain_core.messages import AIMessage

    model = model_name(config)
    if os.getenv("FAKE_LLM") == "1":
        parsed = fake() if callable(fake) else fake
        return parsed, AIMessage(describe(parsed), name=node,
                                 response_metadata={"model_name": "fake", "valid_json": True})

    from langchain_core.exceptions import OutputParserException
    from openai import LengthFinishReasonError
    from pydantic import ValidationError

    llm = get_llm(model).with_structured_output(schema, include_raw=True)
    try:
        out = llm.invoke(messages)
    except (ValidationError, OutputParserException, LengthFinishReasonError) as exc:   # JSON cut off
        return None, AIMessage(f"(invalid answer: {type(exc).__name__})", name=node,
                               response_metadata={"model_name": model, "valid_json": False})
    raw, parsed = out["raw"], out["parsed"]
    content = describe(parsed) if parsed else f"(invalid answer: {out.get('parsing_error')})"
    return parsed, AIMessage(content, name=node, usage_metadata=raw.usage_metadata,
                             response_metadata={"model_name": model, "valid_json": parsed is not None})


# ---------- MCP client ----------

def mcp_connections(root: str) -> dict:
    """How to start the local MCP server, locked to `root`."""
    if getattr(sys, "frozen", False):        # inside agent.exe: the exe hosts the server itself
        command, args = sys.executable, ["--mcp-server"]
    else:
        command, args = sys.executable, ["-m", "agent.mcp_server"]
    return {"organizer": {
        "transport": "stdio",
        "command": command,
        "args": args,
        "env": {"ORGANIZER_ROOT": root},
        "cwd": os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    }}


def mcp_call(root: str, calls: list[tuple[str, dict]]) -> list[dict]:
    """Run several tool calls in one MCP session.

    Returns one item per call: {"ok": True, "data": {...}} or {"ok": False, "error": "..."}.
    A failing call does not stop the ones after it.
    """
    return asyncio.run(_mcp_call(root, calls))


async def _mcp_call(root: str, calls: list[tuple[str, dict]]) -> list[dict]:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(mcp_connections(root))
    results = []
    async with client.session("organizer") as session:
        for name, args in calls:
            res = await session.call_tool(name, args)
            text = res.content[0].text if res.content else ""
            if res.isError:
                results.append({"ok": False, "error": text})
            else:
                results.append({"ok": True, "data": json.loads(text)})
    return results


# ---------- Paths ----------

def folder_in_text(text: str) -> str | None:
    """A folder named inside a message: a quoted path or C:\\... without spaces.
    The Safe-Agents platform sends the folder this way (it has no separate field)."""
    import re
    for quoted, bare in re.findall(r'"([^"]+)"|([A-Za-z]:\\[^\s"]*)', text):
        path = quoted or bare
        if os.path.isdir(path):
            return os.path.abspath(path)
    return None



def is_inside(path: str, root: str) -> bool:
    path, root = os.path.abspath(path), os.path.abspath(root)
    return os.path.normcase(os.path.commonpath([path, root])) == os.path.normcase(root)


# ---------- Classification rules ----------

TYPE_FOLDERS = {
    "מסמכים": "pdf doc docx txt rtf odt xls xlsx csv ppt pptx md",
    "תמונות": "jpg jpeg png gif bmp heic webp svg tif tiff",
    "אודיו": "mp3 wav m4a flac aac ogg",
    "וידאו": "mp4 mov avi mkv wmv webm",
    "ארכיונים": "zip rar 7z tar gz",
    "קוד": "py js ts html css json java c cpp cs sql sh ps1 ipynb",
}
EXT_TO_TYPE = {ext: folder for folder, exts in TYPE_FOLDERS.items() for ext in exts.split()}
OTHER_TYPE = "אחר"

# Built-in keywords for the default categories. New categories get keywords
# from scope_intent through Intent.keyword_rules (milestone 3).
CATEGORY_KEYWORDS = {
    "חשבוניות": ["חשבונית", "קבלה", "invoice", "receipt", "bill"],
    "עבודה": ["עבודה", "work", "ישיבה", "meeting", "דוח", "report", "פרויקט", "project",
              "לקוח", "client", "מצגת", "presentation", "חוזה", "contract"],
    "בית": ["בית", "home", "משפחה", "family", "מתכון", "recipe", "חופשה", "vacation",
            "יום הולדת", "birthday", "ילדים", "kids"],
}


def file_type(ext: str) -> str:
    return EXT_TO_TYPE.get(ext.lower(), OTHER_TYPE)


def category_by_rules(name: str, ext: str, categories: list[str],
                      keyword_rules: dict[str, str]) -> tuple[str | None, float, str]:
    """Return (category, confidence, reason). category None = ambiguous, left for the LLM."""
    stem = os.path.splitext(name)[0].lower()
    for keyword, category in keyword_rules.items():
        if keyword.lower() in stem:
            return category, 0.95, f"name contains '{keyword}'"
    for category, keywords in CATEGORY_KEYWORDS.items():
        if category not in categories:
            continue
        for keyword in keywords:
            if keyword in stem:
                return category, 0.85, f"name contains '{keyword}'"
    if "תמונות" in categories and file_type(ext) == "תמונות":
        return "תמונות", 0.8, "image file"
    return None, 0.0, "no rule matched"


# ---------- Journal / undo ----------

def write_journal(root: str, record: dict) -> str:
    folder = os.path.join(root, JOURNAL_DIR)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"journal-{datetime.now():%Y%m%d-%H%M%S}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    return path


def last_journal(root: str) -> str | None:
    """Newest journal that was not undone yet."""
    paths = sorted(glob.glob(os.path.join(root, JOURNAL_DIR, "journal-*.json")))
    paths = [p for p in paths if not p.endswith(".undone.json")]
    return paths[-1] if paths else None


def count_moved(path: str) -> int:
    with open(path, encoding="utf-8") as f:
        return sum(1 for m in json.load(f)["moves"] if m["status"] == "moved")


def undo_journal(path: str) -> dict:
    """Move every file back, then remove folders this run created if they are empty."""
    with open(path, encoding="utf-8") as f:
        record = json.load(f)
    root = record["root"]
    moved = [m for m in record["moves"] if m["status"] == "moved"]
    calls = [("move_file", {"src": m["to"], "dst": m["from"]}) for m in reversed(moved)]
    out = mcp_call(root, calls) if calls else []

    restored = sum(1 for r in out if r["ok"])
    skipped = [{"file": m["to"], "error": r["error"]}
               for m, r in zip(reversed(moved), out) if not r["ok"]]
    for folder in sorted(record.get("created_dirs", []), key=len, reverse=True):
        try:
            os.rmdir(folder)        # only succeeds when the folder is empty
        except OSError:
            pass
    os.replace(path, path[:-len(".json")] + ".undone.json")   # cannot be undone twice
    return {"restored": restored, "skipped": skipped}
