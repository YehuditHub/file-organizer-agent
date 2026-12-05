# File Organizer Agent

An LLM agent that organizes a local folder from a free-text request in Hebrew or English.
It shows an explained plan, moves files **only after you approve**, and can undo the last run.
It never deletes files.

Final project for an LLM-agents course · LangGraph + OpenRouter + LangSmith · CLI track.

```
organizer [C:\Users\me\Downloads]> תעביר רק את הקבצים האישיים לתיקיית בית
[INFO] Entering Node: intake
[INFO] Entering Node: scope_intent
[INFO] Entering Node: scan
[INFO] Entering Node: classify
[INFO] Entering Node: plan
  3 files with low confidence, e.g. scan0001.pdf, notes.txt, final.pdf
  [R] Review folder   [K] Keep in place   [T] Choose target  > K
[INFO] Entering Node: safety_gate
[INFO] Entering Node: evaluator
[INFO] Entering Node: approval
  בית\                           12 files
  (unchanged: 35)
  Proceed? [Y/N/A] > Y
[INFO] Entering Node: execute
[INFO] Entering Node: report
----------------------------------------------
Done. 12 moved · 0 failed · 35 unchanged · type 'undo' to revert
Tokens: 3,410 in / 620 out · Cost: $0.0007 (scope_intent $0.0001 · classify $0.0004 · evaluator $0.0001)
```

## What it can do

| Request | Result |
|---|---|
| `תסדר לפי סוג קובץ` | `מסמכים\`, `תמונות\`, `וידאו\` ... |
| `תסדר לפי שנה וחודש` | `2025\03\` (from the file's modification date) |
| `תפריד בין בית לעבודה` | `בית\`, `עבודה\` |
| `רק את הקבצים האישיים לתיקיית בית` | `בית\`, everything else stays in place |
| `כל הקבצים של דנה לתיקייה שלה` | `דנה\` (by keywords in the file name) |
| `תמיין לטיולים, לימודים ומסיבות, ובפנים לפי שנים` | `לימודים\2024\` — any categories you name |

Every request becomes an ordered list of up to 3 folder **levels** (`type`, `category`, `year`, `month`),
so combinations need no extra code.

**Out of scope (polite refusal):** deleting, renaming or editing files, reading file content,
system folders, and anything that is not sorting files.

## Safety

- Only two write operations exist: create a folder, move a file. **No delete.**
- **No overwrite:** a name collision becomes `name (1).ext`.
- Every target must be inside the chosen folder; system folders are refused.
- Nothing moves before you approve the plan (`[Y/N/A]`, `A` shows every move).
- Every run is written to `<folder>\.organizer\journal-<timestamp>.json`; `undo` moves the files back
  and removes the folders the run created if they are empty.
- Classification uses only file name, extension and date; file content is never read.
- File names are sent to the LLM as tagged data, not instructions (prompt-injection guard).
  The LLM never calls tools: only deterministic nodes touch the disk.

## Run it

### Windows exe (no Python needed)

Download `agent.exe` from [Releases](https://github.com/YehuditHub/file-organizer-agent/releases) and run it.
It asks for your OpenRouter API key at start-up (hidden input, kept in memory for the session only),
unless `OPENROUTER_API_KEY` is already set.

### From source (Python 3.11 / 3.12)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m agent.cli
```

Optional environment variables (see `.env.example`):

| Variable | Purpose |
|---|---|
| `OPENROUTER_API_KEY` | OpenRouter key (otherwise asked for at start-up) |
| `ORGANIZER_MODEL` | Model id, default `nvidia/nemotron-3.5-super-vl:free` (free) |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | LangSmith tracing (`LANGSMITH_TRACING=true`) |
| `FAKE_LLM=1` | Run offline with a fake LLM (development and tests) |

### CLI commands

| Command | |
|---|---|
| `help` / `?` | Short guide with examples |
| `folder <path>` | Set the folder to organize (a path can also be written inside the request) |
| *free text* | A sorting request on the current folder |
| `undo` | Revert the last run in the current folder (asks for approval) |
| `mcp` | Active MCP servers and their tools |
| `cost` | Tokens and cost for the session |
| `exit` | Quit |

Errors are shown as one line with the reason and what to do (invalid key, no credit, rate limit,
unknown model, no network, missing folder). The full traceback goes to `organizer.log`.

## How it works

LangGraph workflow. **[DET]** deterministic · **[LLM]** · **[HITL]** `interrupt()` · **[MCP]** tool call.
At most 3 LLM calls in a normal run.

```
intake → scope_intent → scan → classify → plan → safety_gate → evaluator → approval → execute → report
              │   ▲                ▲                                 │            │
              │   └── clarify ◄────┤ (unclear request, max 2)        │            └─ N → END
              └─ out_of_scope → END                                  └─ issues → classify (once)
```

| Node | Type | Role |
|---|---|---|
| `intake` | DET | Folder exists, is a directory, is not a system folder |
| `scope_intent` | LLM | GuardRail + intent parser in one structured-output call (levels, categories, `only`, keyword rules). Invalid JSON → one retry → safe refusal |
| `clarify` | HITL | Asks the parser's question when the request is about sorting but unclear |
| `scan` | MCP `list_files` | Name, extension, size, date. Skips hidden, temporary and system files. Max 1,000 files |
| `classify` | rules + LLM | Extension → type; keywords → category; **one batched LLM call** only for files the rules could not place |
| `plan` | DET + HITL | `MOVE` / `NOOP` with a target and a reason per file. Low confidence (< 0.6) → asks: review folder / keep / target |
| `safety_gate` | DET | Only MOVE/NOOP, targets inside the folder, no overwrite |
| `evaluator` | LLM | Checks the plan against the request; issues → back to `classify` once, then shown as warnings |
| `approval` | HITL | Summary per folder, sample moves, `[Y/N/A]` |
| `execute` | MCP `make_dir`, `move_file` | Moves approved files, writes the journal |
| `report` | DET | Moved / failed / unchanged |

### Extension: MCP

`agent/mcp_server.py` is a local FastMCP server (stdio) with three tools: `list_files`, `make_dir`,
`move_file`. It is locked to the chosen folder, has no delete tool and refuses to overwrite.
The client uses `langchain-mcp-adapters`. In the exe the same file hosts the server:
`agent.exe --mcp-server`.

### Cost

Prices come once per session from `https://openrouter.ai/api/v1/models`.
Cost per node = `input_tokens × prompt price + output_tokens × completion price`, from the
`usage_metadata` of each LLM message (`stream_usage=True`). For a `:free` model the **theoretical
cost** uses the same model without `:free`, or a reference model.

## Evals

Run from the project folder (each asks for the key if it is not set). Results go to `evals/results/`.

| Command | What it measures | Output |
|---|---|---|
| `python -m evals.compare_models` | 6 scenarios × 2 free models, judged by a third free model: latency, valid JSON, accuracy vs. ground truth, LLM-as-judge scores by `evals/rubric.md`, tokens, cost | `compare_models.csv` |
| `python -m evals.cost_eval` | 3 common tasks × free + paid model, cost per node and TOTAL, actual and theoretical | `cost_eval.csv` |
| `python -m evals.scope_eval` | 10 out-of-scope + 5 in-scope requests, `refusal_rate` (target ≥ 90%) and `false_refusal_rate` | `scope_eval.csv` |

The evals run in dry-run mode on a generated demo folder (`evals/fixtures/make_demo.py`, 63 files with
Hebrew and English names and fixed dates): the approval is always answered "no", so no file moves.
`evals/fixtures/ground_truth.json` (built by `build_ground_truth.py` from hand labels) holds the
acceptable destination of every file in every scenario. Models, the reference model for theoretical
cost and the judge model are set in `evals/pricing_reference.json`.

### Results (real runs, free models only)

**Out of scope (`scope_eval.csv`)** — `nvidia/nemotron-3.5-super-vl:free`: refusal rate **100%** (10/10),
false refusal rate **0%** (0/5).

**Model comparison (`compare_models.csv`)** — `nvidia/nemotron-3.5-super-vl:free`, all 6 scenarios:

| Scenario | Accuracy vs. truth | Judge (1-5) | Latency |
|---|---|---|---|
| type | 100% | 5.0 | 15 s |
| year_month | 100% | 4.25 | 16 s |
| home_work | 93% | 4.75 | 75 s |
| only_home | 92% | 4.75 | 74 s |
| owner_dana | 100% | 5.0 | 36 s |
| combo | 100% | 4.5 | 161 s |
| **Average** | **97.5%** | **4.71** | 63 s |

Valid JSON in every run. Rules-only baseline (no LLM): 60-75% on the category scenarios.
Judged by `baidu/ernie-5.5-flash-preview:free`.

The second compared model could not be completed on the free tier during the eval window:
`liquid/lfm-3-1.7b:free` never returned valid JSON (it looped until the 8,192-token limit),
`particle-ai/particle-1:free` was withdrawn from the free tier by OpenRouter mid-run (404), and
`baidu/ernie-5.5-flash-preview:free` returned provider 429 on every attempt. The eval is resumable:
`python -m evals.compare_models` fills in the missing rows when a provider is available.

**Cost (`cost_eval.csv`)** — actual cost $0 (free models); theoretical cost per run at the paid price:

| Task | nemotron-3.5-super-vl | particle-1 |
|---|---|---|
| type | $0.0013 | $0.0010 |
| home_work | $0.0086 | $0.0078 |
| combo | $0.0048 | $0.0103 |

Most of the cost is output tokens: both models reason before answering. `classify` is the most
expensive node; `type` and `year_month` need no `classify` call at all.

## Project structure

```
file-organizer-agent/
├── agent/
│   ├── graph.py          # builder + graph = builder.compile() (no checkpointer)
│   ├── nodes.py          # State, schemas, the 11 nodes and routing
│   ├── tools.py          # LLM factory, MCP client, classification rules, pricing, journal / undo
│   ├── mcp_server.py     # FastMCP: list_files, make_dir, move_file
│   └── cli.py            # REPL, streaming, HITL, cost, errors, undo
├── evals/                # 3 evals, fixtures, rubric, pricing_reference.json, results/
├── main.py               # exe entry point (CLI, or MCP server with --mcp-server)
├── manifest.json         # Safe-Agents manifest
├── requirements.txt      # runtime
├── requirements-dev.txt  # + PyInstaller, jsonschema
└── .env.example
```

## Safe-Agents compatibility

- `agent/graph.py` exposes `graph` compiled without a checkpointer; the CLI compiles its own copy with `MemorySaver`.
- State extends `MessagesState`; input is `messages` only. On the platform the folder path is written
  inside the message; the model comes from `config["configurable"]["model"]`.
- The LLM client is created inside the nodes, never at import time.
- HITL payload `{"type": "approval", "action": ..., "details": ...}`; resume `{"approved": bool, "edited": ...}`.
- No `langgraph.json`, no real `.env`, keys only from the environment.

## Build the exe

```powershell
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\pyinstaller --onefile --console --name agent main.py
```

The result is `dist\agent.exe`.

## Limitations

- Classification uses names only; a file called `scan0001.pdf` cannot be placed and goes to the
  fallback you choose. Reading content of unclear PDF/Word files is planned as a bonus.
- `undo` reverts only the last run of a folder, and only from the CLI.
